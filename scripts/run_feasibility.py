"""Fixed-rate 60-second feasibility run; preliminary measurements, not a final comparison."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import logging
import math
from pathlib import Path
from queue import Queue
import subprocess
import threading
import time

from check_connection import DEFAULT_CREDENTIALS, git_commit
from territory_data import verify_files, rows, normalize, digest, result_digest
from territory_platforms import ClickHouse, Snowflake
from run_correctness import safe_error

ROOT = Path(__file__).resolve().parents[1]
DURATION = 60
CHANGE_AT = 20
RATE = 2
WORKERS = 4
MAX_SCHEDULE_LAG = .25


def classify(actual, old, new):
    if old == new and actual == old:
        return 'invariant'
    if actual == new:
        return 'new'
    if actual == old:
        return 'old'
    return 'other'


def percentile(values, fraction):
    values = sorted(values)
    return values[max(0, math.ceil(len(values) * fraction) - 1)] if values else None


def summarize(requests, update):
    result = {'offered': len(requests), 'completed': sum(r['status'] == 'ok' for r in requests),
              'dropped': sum(r['status'] == 'dropped' for r in requests),
              'errors': sum(r['status'] == 'error' for r in requests), 'by_family_phase': {}}
    for family in ('territory_totals', 'portfolio', 'customer'):
        for phase in ('baseline', 'after_submission'):
            subset = [r for r in requests if r['family'] == family and
                      (r['scheduled_seconds'] < CHANGE_AT) == (phase == 'baseline')]
            done = [r for r in subset if r['status'] == 'ok']
            latencies = [r['response_seconds'] for r in done]
            result['by_family_phase'][family + ':' + phase] = {
                'offered': len(subset), 'completed': len(done),
                'p50_seconds': percentile(latencies, .5), 'p95_seconds': percentile(latencies, .95),
                'within_2s_including_drops_errors': sum(r['response_from_schedule_seconds'] <= 2 for r in done),
                'classifications': {c: sum(r['classification'] == c for r in done)
                                    for c in ('old', 'new', 'invariant', 'other')}}
    result['max_schedule_delay_seconds'] = max((r['scheduler_delay_seconds'] for r in requests), default=0)
    primary = sorted([r for r in requests if r['family'] == 'territory_totals' and
                      r.get('actual_start_seconds', -1) >= update.get('submitted_seconds', float('inf'))],
                     key=lambda r: r.get('actual_start_seconds', float('inf')))
    streak, bound, consecutive_completions = 0, None, []
    for r in primary:
        streak = streak + 1 if r.get('classification') == 'new' else 0
        consecutive_completions = (consecutive_completions + [r['completed_seconds']]) if streak else []
        if streak == 2 and bound is None:
            bound = max(consecutive_completions[-2:]) - update['submitted_seconds']
    result['two_consecutive_current_total_reports_observed_within_seconds'] = bound
    result['primary_report_sampling_interval_seconds'] = 3 / RATE
    result['primary_later_regressions'] = sum(r.get('classification') != 'new' for r in primary
        if bound is not None and r.get('actual_start_seconds', -1) >= update['submitted_seconds'] + bound)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--platform', required=True, choices=['snowflake', 'clickhouse'])
    parser.add_argument('--data', required=True, type=Path)
    parser.add_argument('--prefix', required=True)
    parser.add_argument('--credentials', type=Path, default=DEFAULT_CREDENTIALS)
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    manifest = verify_files(args.data)
    if manifest['sales'] > 1_000_000 or manifest['customers'] > 100_000:
        raise ValueError('This feasibility version is limited to the 1M-row correctness dataset')
    expected = json.loads((args.data / 'expected.json').read_text())
    changes = list(rows(args.data / 'changes_10.csv.gz'))
    reset = [(c, (c - 1) % manifest['territories'] + 1) for c, _ in changes]
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    output = ROOT / 'results/feasibility' / f'{stamp}_{args.platform}.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    record = {'kind': 'fixed_rate_feasibility', 'is_final_benchmark': False,
              'platform': args.platform, 'prefix': args.prefix, 'started_at_utc': datetime.now(timezone.utc).isoformat(),
              'protocol': {'duration_seconds': DURATION, 'change_at_seconds': CHANGE_AT,
                           'offered_requests_per_second': RATE, 'workers': WORKERS, 'update_percent': 10,
                           'max_scheduler_lag_seconds': MAX_SCHEDULE_LAG,
                           'read_target_seconds': 2, 'freshness_diagnostic_target_seconds': 30,
                           'family_mix': 'equal thirds; rotate predeclared parameters within each family',
                           'queue': 'none; drop offered request if all workers busy or scheduler >250ms late',
                           'freshness': 'two consecutive current all-territory reports; polling bound, not exact visibility time'},
              'dataset_manifest_sha256': digest(args.data / 'manifest.json'),
              'oracle_sha256': digest(args.data / 'expected.json'),
              'source_sha256': {p.name: digest(p) for p in (ROOT / 'scripts').glob('*.py')},
              'lockfile_sha256': digest(ROOT / 'uv.lock'),
              'git_commit': git_commit(ROOT),
              'requests': [], 'update': {}, 'status': 'running'}
    control, clients, touched, update_version = None, [], False, None
    executor = None
    try:
        def connect(worker=False):
            if args.platform == 'snowflake':
                return Snowflake(args.prefix, suspend_on_close=not worker,
                                 query_tag='territory_feasibility_' + stamp, credentials=args.credentials)
            return ClickHouse(args.prefix, credentials=args.credentials)

        control = connect()
        if args.platform == 'snowflake':
            monitor = control.execute("SHOW RESOURCE MONITORS LIKE 'BENCHMARK_PILOT_MONITOR'")
            record['monitor_before'] = monitor
            if not monitor or float(monitor[0][2]) >= 2:
                raise RuntimeError('Pilot credit guard reached')
        if normalize(control.fact_totals()) != expected['fact_totals']:
            raise AssertionError('Data conservation preflight failed')
        latest_version = int(control.execute(f'SELECT MAX(version) FROM {control.base}_customers')[0][0])
        control.update(reset, latest_version + 1)
        touched, update_version = True, latest_version + 2
        for case in manifest['query_cases']:
            if normalize(control.report(case)) != expected['0'][case['name']]:
                raise AssertionError('Baseline reset/warmup validation failed')
        record['configuration'] = control.snapshot()
        clients = [connect(worker=True) for _ in range(WORKERS)]
        # Initialize/warm each connection outside the timed window.
        for client in clients:
            case = manifest['query_cases'][0]
            if normalize(client.report(case)) != expected['0'][case['name']]:
                raise AssertionError('Worker warmup mismatch')
        pool = Queue()
        for client in clients:
            pool.put(client)
        slots = threading.BoundedSemaphore(WORKERS)
        family_order = ('territory_totals', 'portfolio', 'customer')
        family_cases = {f: [c for c in manifest['query_cases'] if c['family'] == f] for f in family_order}
        executor = ThreadPoolExecutor(max_workers=WORKERS + 1)
        futures = []
        base = time.monotonic()
        cpu_start = time.process_time()
        update_future = None

        def change():
            record['update']['submitted_seconds'] = time.monotonic() - base
            try:
                control.update(changes, update_version)
                record['update']['status'] = 'acknowledged'
            except Exception as exc:
                record['update'].update(status='error', message=safe_error(exc, args.credentials))
            record['update']['completed_seconds'] = time.monotonic() - base

        def request(case, item):
            client = pool.get()
            item['actual_start_seconds'] = time.monotonic() - base
            try:
                actual = normalize(client.report(case))
                item['completed_seconds'] = time.monotonic() - base
                item.update(status='ok', classification=classify(actual, expected['0'][case['name']], expected['10'][case['name']]),
                            result_sha256=result_digest(actual), row_count=len(actual), query_id=client.operations[-1]['query_id'])
                if item['classification'] == 'other':
                    item['actual'] = actual
            except Exception as exc:
                item.update(status='error', completed_seconds=time.monotonic() - base, message=safe_error(exc, args.credentials))
            finally:
                item['response_seconds'] = item['completed_seconds'] - item['actual_start_seconds']
                item['response_from_schedule_seconds'] = item['completed_seconds'] - item['scheduled_seconds']
                pool.put(client)
                slots.release()

        for i in range(DURATION * RATE):
            scheduled = i / RATE
            time.sleep(max(0, base + scheduled - time.monotonic()))
            if update_future is None and scheduled >= CHANGE_AT:
                update_future = executor.submit(change)
            family = family_order[i % 3]
            candidates = family_cases[family]
            case = candidates[(i // 3) % len(candidates)]
            lag = time.monotonic() - base - scheduled
            item = {'sequence': i, 'case': case['name'], 'family': family,
                    'scheduled_seconds': scheduled, 'scheduler_delay_seconds': lag}
            record['requests'].append(item)
            if lag > MAX_SCHEDULE_LAG:
                item.update(status='dropped', reason='scheduler_late')
            elif not slots.acquire(blocking=False):
                item.update(status='dropped', reason='workers_busy')
            else:
                futures.append(executor.submit(request, case, item))
        for future in futures:
            future.result()
        if update_future:
            update_future.result()
        record['timed_wall_seconds'] = time.monotonic() - base
        record['client_process_cpu_seconds'] = time.process_time() - cpu_start
        if record['update'].get('status') != 'acknowledged':
            raise AssertionError('Update not acknowledged')
        for case in manifest['query_cases']:
            if normalize(control.report(case)) != expected['10'][case['name']]:
                raise AssertionError('Post-run reference reports are not current')
        record['summary'] = summarize(record['requests'], record['update'])
        record['status'] = 'completed'
    except Exception as exc:
        record.update(status='failed', error_type=type(exc).__name__, error_message=safe_error(exc, args.credentials))
    finally:
        if executor:
            executor.shutdown(wait=True)
        for client in clients:
            try:
                client.close()
            except Exception as exc:
                record.setdefault('cleanup_errors', []).append(safe_error(exc, args.credentials))
        if control:
            try:
                if touched:
                    control.update(reset, update_version + 1)
                    if normalize(control.report(manifest['query_cases'][0])) != expected['0'][manifest['query_cases'][0]['name']]:
                        raise AssertionError('Cleanup mapping reset mismatch')
                    record['mapping_restored'] = True
            except Exception as exc:
                record.setdefault('cleanup_errors', []).append(safe_error(exc, args.credentials))
            finally:
                try:
                    control.close()
                    record['cleanup_snapshot'] = getattr(control, 'cleanup_snapshot', None)
                except Exception as exc:
                    record.setdefault('cleanup_errors', []).append(safe_error(exc, args.credentials))
            record['control_operations'] = control.operations
            record['worker_operations'] = [client.operations for client in clients]
        if record.get('cleanup_errors'):
            record['status'] = 'failed'
        record['completed_at_utc'] = datetime.now(timezone.utc).isoformat()
        output.write_text(json.dumps(record, indent=2, default=str) + '\n')
    print(json.dumps({'status': record['status'], 'evidence': str(output.relative_to(ROOT)),
                      'summary': record.get('summary'), 'error': record.get('error_message'),
                      'cleanup_errors': record.get('cleanup_errors')}, indent=2))
    return 0 if record['status'] == 'completed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
