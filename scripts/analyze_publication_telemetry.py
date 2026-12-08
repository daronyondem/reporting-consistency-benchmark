"""Match every timed client statement to server evidence; retain billing limitations."""

import argparse
import json
from pathlib import Path
import statistics

from territory_data import digest

ROOT = Path(__file__).resolve().parents[1]


def records(query):
    return [dict(zip([c.lower() for c in query['columns']], row)) for row in query.get('rows', [])]


def main(paths):
    analysis = json.loads((ROOT / 'results/publication-performance/analysis-v1.json').read_text())
    output = {'kind': 'publication_performance_telemetry_analysis', 'platforms': {}}
    for path in paths:
        path = path.resolve()
        raw = json.loads(path.read_text())
        name = raw['platform']
        if name in output['platforms']:
            raise ValueError('Choose exactly one telemetry capture per platform')
        queries = {q['name']: q for q in raw['queries']}
        history = queries['query_history']
        if history['status'] != 'passed':
            raise ValueError('Query history collection did not succeed')
        indexed = {}
        for row in records(history):
            indexed.setdefault(row['query_id'], []).append(row)
        runs = [json.loads((ROOT / r['evidence']).read_text())
                for r in analysis['per_run'] if r['platform'] == name]
        requests = [r for run in runs for r in run['requests']]
        ids = [qid for r in requests for qid in r['query_ids']]
        if len(ids) != len(set(ids)):
            raise AssertionError('Timed statement IDs were reused')
        matched = [qid for qid in ids if qid in indexed]
        missing = [qid for qid in ids if qid not in indexed]
        duplicates = {qid: len(indexed[qid]) for qid in matched if len(indexed[qid]) != 1}
        item = {'evidence': str(path.relative_to(ROOT)), 'sha256': digest(path),
                'captured_at_utc': raw['completed_at_utc'],
                'timed_reports': len(requests), 'timed_statement_ids': len(ids),
                'matched_statement_ids': len(matched), 'missing_statement_ids': missing,
                'duplicate_history_ids': duplicates,
                'statements_per_report': sorted(set(len(r['query_ids']) for r in requests)),
                'collection_queries': {key: {'status': q['status'], 'rows': len(q.get('rows', [])),
                    'error_code': q.get('error_code'), 'error_message': q.get('error_message')}
                    for key, q in queries.items()},
                'cleanup': raw.get('cleanup_snapshot'),
                'monitor_before': raw.get('monitor_before'),
                'active_table_snapshot': records(queries['active_table_bytes']),
                'billing_rows': {key: records(q) for key, q in queries.items()
                    if q['status'] == 'passed' and ('metering' in key or 'usage' in key)}}
        if not missing and not duplicates:
            server_rows = [indexed[qid][0] for qid in ids]
            duration_field = 'total_elapsed_time' if name == 'snowflake' else 'query_duration_ms'
            item['server_statement_duration_median_ms'] = statistics.median(
                row[duration_field] for row in server_rows)
            item['server_report_statement_sum_median_ms'] = statistics.median(
                sum(indexed[qid][0][duration_field] for qid in r['query_ids']) for r in requests)
            item['server_duration_field'] = duration_field
            if name == 'snowflake':
                item['timed_compilation_ms'] = sum(row['compilation_time'] for row in server_rows)
                item['timed_execution_ms'] = sum(row['execution_time'] for row in server_rows)
                item['timed_provisioning_queue_ms'] = sum(row['queued_provisioning_time'] for row in server_rows)
                item['timed_overload_queue_ms'] = sum(row['queued_overload_time'] for row in server_rows)
                item['timed_bytes_scanned'] = sum(row['bytes_scanned'] for row in server_rows)
            else:
                item['timed_read_rows'] = sum(row['read_rows'] for row in server_rows)
                item['timed_read_bytes'] = sum(row['read_bytes'] for row in server_rows)
        item['server_duration_caveat'] = ('Vendor timing and byte counters have different boundaries. '
            'The shared comparative latency measure is client response from scheduled arrival; '
            'client minus server is not a network-only measurement.')
        item['dimension_storage_per_run'] = []
        for run in runs:
            tables = [row for row in item['active_table_snapshot']
                      if str(row.get('table_name', row.get('name', ''))).lower().startswith(run['prefix'].lower() + '_')]
            item['dimension_storage_per_run'].append({
                'repetition': run['repetition'],
                'active_bytes': sum(row.get('bytes', row.get('total_bytes', 0)) for row in tables),
                'rows_by_table': {str(row.get('table_name', row.get('name'))):
                                 row.get('row_count', row.get('total_rows')) for row in tables}})
        output['platforms'][name] = item
    if set(output['platforms']) != {'snowflake', 'clickhouse'}:
        raise ValueError('Both platforms required')
    destination = ROOT / 'results/publication-performance/telemetry-analysis-v1.json'
    destination.write_text(json.dumps(output, indent=2) + '\n')
    lines = ['## Post-run server verification', '',
             '| Platform | Timed reports | Client SQL statements matched | Statements per report |',
             '|---|---:|---:|---:|']
    for name, item in output['platforms'].items():
        stmt_counts = ', '.join(map(str, item['statements_per_report']))
        lines.append(f"| {name} | {item['timed_reports']} | {item['matched_statement_ids']}/{item['timed_statement_ids']} | {stmt_counts} |")
    lines += ['', 'The complete two-statement ClickHouse report path includes reading the committed version '
              'set and executing the aggregation. Snowflake executes one joined report statement. These counts '
              'describe the tested implementations, not a minimum for every possible implementation.', '',
              'Server timings are diagnostic because vendor boundaries differ; no client-minus-server value '
              'is labeled network latency. Missing billing rows or denied currency views are retained and do '
              'not imply zero charges. The compute model above remains separate from actual account billing.', '',
              '[Telemetry reconciliation and billing evidence](../results/publication-performance/telemetry-analysis-v1.json).', '',
              '| Diagnostic | Snowflake | ClickHouse |', '|---|---:|---:|',
              f"| Median sum of server statement durations per report | {output['platforms']['snowflake'].get('server_report_statement_sum_median_ms')} ms | {output['platforms']['clickhouse'].get('server_report_statement_sum_median_ms')} ms |", '',
              'The lower ClickHouse server-duration sum and lower Snowflake client median can coexist: '
              'the tested report paths use different numbers of requests, drivers and query plans. This '
              'is not a causal isolation of network or coordination overhead.', '',
              'The telemetry analysis also retains active dimension rows and bytes for each run. '
              'These are metadata snapshots from different storage engines, not average billed storage, '
              'a long-term growth rate or an infrastructure-cost advantage. ClickHouse histories include '
              'unpublished customer versions. History retention/compaction was not tested.', '',
              '| Platform / repetition | Active dimension bytes |', '|---|---:|']
    for name, item in output['platforms'].items():
        for run in item['dimension_storage_per_run']:
            lines.append(f"| {name} {run['repetition']} | {run['active_bytes']:,} |")
    lines.append('')
    report = ROOT / 'docs/coherent-report-performance-results-v1.md'
    text = report.read_text().split('\n## Post-run server verification')[0]
    report.write_text(text.rstrip() + '\n\n' + '\n'.join(lines))
    print(json.dumps({name: {key: value for key, value in item.items()
        if key in ('timed_reports', 'timed_statement_ids', 'matched_statement_ids', 'missing_statement_ids',
                   'duplicate_history_ids', 'server_report_statement_sum_median_ms')}
        for name, item in output['platforms'].items()}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('telemetry', type=Path, nargs=2)
    main(parser.parse_args().telemetry)
