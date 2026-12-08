"""Bounded, checkpointed multi-table publication probe; not a throughput benchmark."""

import argparse
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import subprocess
import time

from check_connection import DEFAULT_CREDENTIALS, git_commit
from run_correctness import safe_error
from territory_data import digest, normalize, rows, verify_files
from territory_platforms import ClickHouse, Snowflake, identifier

ROOT = Path(__file__).resolve().parents[1]


def quota(territory, state):
    return 500_000_000 + territory * 1_000_000 + (territory % 5 - 2) * 25_000_000 * state


class Recorder:
    def __init__(self, record, credentials=DEFAULT_CREDENTIALS):
        self.record = record
        self.credentials = credentials
        self.started = time.monotonic()

    def sql(self, connection, role, sql, allow_error=False):
        if time.monotonic() - self.started > 600:
            raise TimeoutError('Ten-minute probe guard reached')
        event = {'role': role, 'sql': sql, 'started_seconds': time.monotonic() - self.started}
        before = time.monotonic()
        try:
            result = connection.execute(sql)
            event.update(status='ok', query_id=connection.operations[-1]['query_id'])
            return result
        except Exception as exc:
            event.update(status='error', error_type=type(exc).__name__,
                         error_code=getattr(exc, 'errno', getattr(exc, 'code', None)),
                         error_message=safe_error(exc, self.credentials), query_id=getattr(exc, 'sfqid', None))
            if not allow_error:
                raise
            return None
        finally:
            event['elapsed_seconds'] = time.monotonic() - before
            self.record['events'].append(event)

    def insert(self, connection, table, data, columns):
        if time.monotonic() - self.started > 600:
            raise TimeoutError('Ten-minute probe guard reached')
        before = time.monotonic()
        connection.insert_rows(table, data, columns)
        self.record['events'].append({'role': 'writer', 'operation': 'native_insert',
                                     'table': table, 'rows': len(data), 'columns': columns,
                                     'payload_sha256': __import__('hashlib').sha256(
                                         json.dumps(data, separators=(',', ':')).encode()).hexdigest(),
                                     'status': 'ok', 'query_id': connection.operations[-1]['query_id'],
                                     'elapsed_seconds': time.monotonic() - before})

    def command(self, connection, sql, allow_error=False):
        """Control statements must not acquire the query API's FORMAT Native suffix."""
        event = {'role': 'writer', 'sql': sql, 'api': 'command'}
        before = time.monotonic()
        try:
            result = connection.client.command(sql)
            qid = getattr(result, 'query_id', None)
            event.update(status='ok', query_id=qid() if callable(qid) else qid)
            return True
        except Exception as exc:
            event.update(status='error', error_type=type(exc).__name__,
                         error_code=getattr(exc, 'errno', getattr(exc, 'code', None)),
                         error_message=safe_error(exc, self.credentials))
            if not allow_error:
                raise
            return False
        finally:
            event['elapsed_seconds'] = time.monotonic() - before
            self.record['events'].append(event)


def report_sql(sales, customers, quotas):
    return f'''SELECT c.territory_id, COUNT(*), SUM(s.revenue_cents), q.quota_cents
FROM {sales} s INNER JOIN {customers} c ON s.customer_id=c.customer_id
INNER JOIN {quotas} q ON c.territory_id=q.territory_id
WHERE s.sale_day >= 0 AND s.sale_day < 90
GROUP BY c.territory_id, q.quota_cents ORDER BY c.territory_id'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--platform', choices=['snowflake', 'clickhouse'], required=True)
    parser.add_argument('--data', type=Path, default=ROOT / 'data/territory_1m_v1')
    parser.add_argument('--prefix', required=True)
    parser.add_argument('--credentials', type=Path, default=DEFAULT_CREDENTIALS)
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    identifier(args.prefix)
    manifest = verify_files(args.data)
    if (manifest['sales'], manifest['customers'], manifest['territories']) != (1_000_000, 100_000, 100):
        raise ValueError('Probe is fixed to the original 1M/100k/100 dataset')
    prior = json.loads((args.data / 'expected.json').read_text())
    expected = {str(state): [r + [quota(r[0], state)] for r in prior[str(10 * state)]['territory_totals_90d']]
                for state in (0, 1)}
    mixed = {f'{mapping}_{quotas}': [r + [quota(r[0], quotas)]
                                  for r in prior[str(mapping * 10)]['territory_totals_90d']]
             for mapping, quotas in ((0, 1), (1, 0))}
    if len({json.dumps(v) for v in [*expected.values(), *mixed.values()]}) != 4:
        raise AssertionError('Old/new/mixed reference states must be distinguishable')
    changes = list(rows(args.data / 'changes_10.csv.gz'))
    changed_ids = {c for c, _ in changes}
    # This customer has sales and is never touched by successful batches. It detects
    # accidental publication of previously failed versions after a later success.
    sentinel = next(c for _, c, _, _ in rows(args.data / 'sales.csv.gz') if c not in changed_ids)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    output = ROOT / 'results/atomic-publication' / f'{stamp}_{args.platform}.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    record = {'kind': 'atomic_publication_capability_probe', 'is_throughput_benchmark': False,
              'platform': args.platform, 'prefix': args.prefix, 'status': 'running',
              'started_at_utc': datetime.now(timezone.utc).isoformat(), 'manifest': manifest,
              'expected': expected, 'mixed_expected': mixed, 'sentinel_customer_id': sentinel,
              'oracle_sha256': digest(args.data / 'expected.json'),
              'protocol_sha256': digest(ROOT / 'docs/atomic-publication-protocol-v1.md'),
              'source_sha256': {p.name: digest(p) for p in (ROOT / 'scripts').glob('*.py')},
              'lockfile_sha256': digest(ROOT / 'uv.lock'),
              'git_commit': git_commit(ROOT),
              'events': [], 'checks': [], 'batches': []}
    rec = Recorder(record, args.credentials)
    writer = reader = None
    sf = args.platform == 'snowflake'
    transaction_open = False
    try:
        if sf:
            writer = Snowflake(args.prefix, query_tag='atomic_publication_capability_probe_v1', credentials=args.credentials)
            monitor = rec.sql(writer, 'writer', "SHOW RESOURCE MONITORS LIKE 'BENCHMARK_PILOT_MONITOR'")
            record['monitor_before'] = monitor
            if not monitor or float(monitor[0][2]) >= 2:
                raise RuntimeError('Monitor missing or two-credit preflight guard reached')
            reader = Snowflake(args.prefix, suspend_on_close=False, query_tag='atomic_publication_probe_reader_v1', credentials=args.credentials)
            record['version'] = rec.sql(writer, 'writer', 'SELECT CURRENT_VERSION(), CURRENT_REGION()')
            record['consistency'] = rec.sql(writer, 'writer', "SHOW PARAMETERS LIKE 'READ_CONSISTENCY_MODE' IN SESSION")
        else:
            writer = ClickHouse(args.prefix, credentials=args.credentials)
            reader = ClickHouse(args.prefix, credentials=args.credentials)
            # Query-level sequential consistency applies to each SharedMergeTree read.
            reader.client.set_client_setting('select_sequential_consistency', 1)
            record['version'] = rec.sql(writer, 'writer', 'SELECT version()')
            begin = rec.command(writer, 'BEGIN TRANSACTION', allow_error=True)
            record['native_begin_succeeded'] = begin
            if begin:
                rec.command(writer, 'ROLLBACK')
            record['consistency'] = rec.sql(reader, 'reader', "SELECT name, value FROM system.settings WHERE name IN ('select_sequential_consistency', 'use_query_cache', 'async_insert') ORDER BY name")
        base = writer.base
        customers, quotas, published = base + '_customers', base + '_quotas', base + '_published'
        sales = ('BENCHMARK_DB.WORKLOAD.' if sf else 'benchmark_territory.') + 'territory_1m_v1_sales'
        totals = normalize(rec.sql(reader, 'reader', f'SELECT COUNT(*), SUM(revenue_cents) FROM {sales}'))
        if totals != prior['fact_totals']:
            raise AssertionError('Existing immutable fact table differs from original oracle')
        if sf:
            rec.sql(writer, 'writer', f'''CREATE TRANSIENT TABLE {customers} DATA_RETENTION_TIME_IN_DAYS=0 AS
SELECT ROW_NUMBER() OVER (ORDER BY SEQ4()) AS customer_id,
MOD(customer_id-1,100)+1 AS territory_id, 1::NUMBER(18,0) AS version
FROM TABLE(GENERATOR(ROWCOUNT=>100000))''')
            rec.sql(writer, 'writer', f'''CREATE TRANSIENT TABLE {quotas}
(territory_id NUMBER(6,0), quota_cents NUMBER(18,0), version NUMBER(18,0)) DATA_RETENTION_TIME_IN_DAYS=0''')
            values = ','.join(f'({t},{quota(t, 0)},1)' for t in range(1, 101))
            rec.sql(writer, 'writer', f'INSERT INTO {quotas} VALUES {values}')
        else:
            rec.sql(writer, 'writer', f'''CREATE TABLE {customers}
(customer_id UInt64, territory_id UInt16, version UInt64) ENGINE=MergeTree ORDER BY (customer_id, version)''')
            rec.sql(writer, 'writer', f'''CREATE TABLE {quotas}
(territory_id UInt16, quota_cents Int64, version UInt64) ENGINE=MergeTree ORDER BY (territory_id, version)''')
            rec.sql(writer, 'writer', f'CREATE TABLE {published} (version UInt64) ENGINE=MergeTree ORDER BY version')
            rec.insert(writer, customers, list(rows(args.data / 'customers.csv.gz')), ['customer_id', 'territory_id', 'version'])
            rec.insert(writer, quotas, [(t, quota(t, 0), 1) for t in range(1, 101)], ['territory_id', 'quota_cents', 'version'])
            rec.insert(writer, published, [(1,)], ['version'])
        record['ddl'] = {name: rec.sql(writer, 'writer',
                            f"SELECT GET_DDL('TABLE', '{table}')" if sf else f'SHOW CREATE TABLE {table}')
                         for name, table in [('customers', customers), ('quotas', quotas)] + ([] if sf else [('published', published)])}

        def observe(label, want, allow_previous=False, diagnostic=False):
            actual = None
            for attempt in range(5 if allow_previous else 1):
                start = time.monotonic()
                pinned = None
                c, q = customers, quotas
                if not sf:
                    if diagnostic:
                        where = ''
                    else:
                        pinned = [int(r[0]) for r in rec.sql(reader, 'reader', f'SELECT DISTINCT version FROM {published} ORDER BY version')]
                        if not pinned:
                            raise AssertionError('No published baseline')
                        where = ' WHERE version IN (' + ','.join(map(str, pinned)) + ')'
                    c = f'(SELECT customer_id, argMax(territory_id, version) AS territory_id FROM {customers}{where} GROUP BY customer_id)'
                    q = f'(SELECT territory_id, argMax(quota_cents, version) AS quota_cents FROM {quotas}{where} GROUP BY territory_id)'
                actual = normalize(rec.sql(reader, 'reader', report_sql(sales, c, q)))
                kind = next((f'state_{k}' for k, v in expected.items() if actual == v), None)
                if kind is None:
                    kind = next((f'mixed_{k}' for k, v in mixed.items() if actual == v), 'other')
                passed = actual == expected[str(want)]
                record['checks'].append({'label': label, 'attempt': attempt, 'diagnostic_only': diagnostic,
                                         'wanted_state': want, 'classification': kind, 'passed': passed,
                                         'pinned_versions': pinned, 'actual': actual,
                                         'elapsed_seconds': time.monotonic() - start})
                if diagnostic or passed:
                    return
                # After commit a complete previous state is allowed briefly; any mixed
                # or unknown result is a failure, not something polling can conceal.
                if not allow_previous or not kind.startswith('state_'):
                    break
                time.sleep(.25)
            raise AssertionError(f'Unexpected report at {label}: {record["checks"][-1]["classification"]}')

        current = 0
        observe('baseline', current, allow_previous=True)
        for offset in range(6):
            version = offset + 2
            fail = offset % 2 == 1
            target = 1 - current
            label = f'v{version}_' + ('abort' if fail else 'commit')
            batch = {'version': version, 'failure_injected': fail, 'before_state': current, 'target_state': target}
            record['batches'].append(batch)
            observe(label + '_before', current)
            started = time.monotonic()
            if sf:
                rec.sql(writer, 'writer', 'BEGIN TRANSACTION')
                transaction_open = True
            update_rows = changes if target else [(c, (c - 1) % 100 + 1) for c, _ in changes]
            if fail:
                update_rows = update_rows[:-1] + [(sentinel, sentinel % 100 + 1)]
            if sf:
                values = ','.join(f'({c},{t})' for c, t in update_rows)
                rec.sql(writer, 'writer', f'''MERGE INTO {customers} t
USING (SELECT column1 AS customer_id, column2 AS territory_id FROM VALUES {values}) s
ON t.customer_id=s.customer_id WHEN MATCHED THEN UPDATE SET t.territory_id=s.territory_id, t.version={version}''')
            else:
                rec.insert(writer, customers, [(c, t, version) for c, t in update_rows], ['customer_id', 'territory_id', 'version'])
            observe(label + '_after_customers', current)
            if not sf:
                observe(label + '_unfiltered_diagnostic', current, diagnostic=True)
            if fail:
                failure_result = rec.sql(writer, 'writer', f'INSERT INTO {quotas} (nonexistent_column_for_failure_probe) VALUES (1)', allow_error=True)
                if failure_result is not None:
                    raise AssertionError('Injected invalid-column statement unexpectedly succeeded')
                batch['failure_event_index'] = len(record['events']) - 1
                observe(label + '_after_error_before_abort', current)
                if sf:
                    rec.sql(writer, 'writer', 'ROLLBACK')
                    transaction_open = False
                # ClickHouse staged rows remain uncommitted in application terms:
                # publish no marker. Future readers exclude their exact batch ID.
                batch['publication_or_abort_wall_seconds'] = time.monotonic() - started
                observe(label + '_after_abort', current)
            else:
                if sf:
                    rec.sql(writer, 'writer', f'''UPDATE {quotas} SET quota_cents=500000000+territory_id*1000000
+(MOD(territory_id,5)-2)*25000000*{target}, version={version}''')
                else:
                    rec.insert(writer, quotas, [(t, quota(t, target), version) for t in range(1, 101)], ['territory_id', 'quota_cents', 'version'])
                observe(label + '_after_quotas_before_publish', current)
                if sf:
                    rec.sql(writer, 'writer', 'COMMIT')
                    transaction_open = False
                else:
                    rec.insert(writer, published, [(version,)], ['version'])
                batch['publication_or_abort_wall_seconds'] = time.monotonic() - started
                current = target
                observe(label + '_after_publish', current, allow_previous=True)
        record['final_fact_totals'] = normalize(rec.sql(reader, 'reader', f'SELECT COUNT(*), SUM(revenue_cents) FROM {sales}'))
        if record['final_fact_totals'] != prior['fact_totals']:
            raise AssertionError('Immutable facts changed during probe')
        if not sf:
            record['retained_rows'] = {name: rec.sql(reader, 'reader', f'SELECT COUNT(*) FROM {table}')
                                       for name, table in [('customers', customers), ('quotas', quotas), ('published', published)]}
        record['status'] = 'passed'
    except Exception as exc:
        record.update(status='failed', error_type=type(exc).__name__,
                      error_code=getattr(exc, 'errno', getattr(exc, 'code', None)), error_message=safe_error(exc, args.credentials))
    finally:
        if writer and transaction_open:
            try:
                # Cleanup must run even if the outer ten-minute experiment guard expired.
                writer.execute('ROLLBACK')
                record['emergency_rollback'] = 'ok'
            except Exception as exc:
                record['emergency_rollback'] = safe_error(exc, args.credentials)
        for role, client in [('reader', reader), ('writer', writer)]:
            if client:
                try:
                    client.close()
                    if role == 'writer':
                        record['cleanup_snapshot'] = getattr(client, 'cleanup_snapshot', None)
                except Exception as exc:
                    record.update(status='failed', cleanup_error=safe_error(exc, args.credentials))
                record[role + '_operations'] = client.operations
        record['completed_at_utc'] = datetime.now(timezone.utc).isoformat()
        record['wall_seconds_not_performance_comparison'] = time.monotonic() - rec.started
        output.write_text(json.dumps(record, indent=2, default=str) + '\n')
    checks = [c for c in record['checks'] if not c['diagnostic_only']]
    print(json.dumps({'status': record['status'], 'platform': args.platform,
                      'report_observations': len(checks), 'matched_expected_immediately': sum(c['passed'] for c in checks),
                      'evidence': str(output.relative_to(ROOT)), 'error_type': record.get('error_type'),
                      'error_code': record.get('error_code')}, indent=2))
    return 0 if record['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
