"""Load a bounded pilot and compare both mapping states with SQLite. No latency claims."""

import argparse
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import subprocess
import time

from territory_data import verify_files, rows, normalize, digest
from territory_platforms import ClickHouse, Snowflake
from check_connection import read_credentials, DEFAULT_CREDENTIALS

ROOT = Path(__file__).resolve().parents[1]


def safe_error(exc):
    message = str(exc)
    for config in read_credentials(DEFAULT_CREDENTIALS).values():
        for value in config.values():
            if isinstance(value, str) and len(value) > 3:
                message = message.replace(value, '[redacted]')
    return message


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--platform', required=True, choices=['clickhouse', 'snowflake'])
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--prefix', required=True)
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    manifest = verify_files(args.data)
    if manifest['sales'] > 1_000_000 or manifest['customers'] > 100_000:
        raise ValueError('Correctness stage is capped at 1M sales / 100k customers')
    expected = json.loads((args.data / 'expected.json').read_text())
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    output = ROOT / 'results/correctness' / f'{stamp}_{args.platform}.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    record = {'kind': 'cloud_correctness_pilot', 'is_benchmark_result': False,
              'platform': args.platform, 'prefix': args.prefix,
              'started_at_utc': datetime.now(timezone.utc).isoformat(),
              'dataset_manifest': manifest, 'oracle_sha256': digest(args.data / 'expected.json'),
              'source_sha256': {p.name: digest(p) for p in (ROOT / 'scripts').glob('*.py')},
              'lockfile_sha256': digest(ROOT / 'uv.lock'),
              'git_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
              'checks': [], 'updates': [], 'status': 'running'}
    client = None
    started = time.monotonic()
    try:
        client = (ClickHouse if args.platform == 'clickhouse' else Snowflake)(args.prefix)
        client.setup()
        client.load(args.data)
        record['configuration'] = client.snapshot()
        for phase, pct, version in [('baseline', 0, 1), ('small_change', 1, 2), ('reset_small', 0, 3),
                                    ('large_change', 10, 4), ('reset_large', 0, 5)]:
            if time.monotonic() - started > 600:
                raise TimeoutError('Ten-minute correctness stage guard reached')
            if version > 1:
                prior = 1 if phase == 'reset_small' else 10
                changes = list(rows(args.data / f'changes_{pct or prior:02}.csv.gz'))
                if pct == 0:
                    changes = [(c, (c - 1) % manifest['territories'] + 1) for c, _ in changes]
                before = time.monotonic()
                client.update(changes, version)
                record['updates'].append({'phase': phase, 'changed_customers': len(changes),
                                          'version': version, 'acknowledged_seconds': time.monotonic() - before})
            # Bounded convergence allowance, separate from a measured freshness experiment.
            converged = False
            for attempt in range(5):
                round_checks = []
                for case in manifest['query_cases']:
                    actual = normalize(client.report(case))
                    want = expected[str(pct)][case['name']]
                    round_checks.append({'phase': phase, 'attempt': attempt, 'case': case['name'],
                                         'passed': actual == want, 'actual': actual, 'expected': want})
                record['checks'].extend(round_checks)
                if all(c['passed'] for c in round_checks):
                    converged = True
                    break
                time.sleep(1)
            if not converged:
                raise AssertionError(f'Results did not converge during {phase}')
            if normalize(client.fact_totals()) != expected['fact_totals']:
                raise AssertionError('Fact conservation check failed')
        record['status'] = 'passed'
    except Exception as exc:
        record.update(status='failed', error_type=type(exc).__name__, error_code=getattr(exc, 'errno', getattr(exc, 'code', None)), error_message=safe_error(exc))
    finally:
        if client:
            try:
                client.close()
                record['connection_closed'] = True
                record['cleanup_snapshot'] = getattr(client, 'cleanup_snapshot', None)
            except Exception as exc:
                record.update(cleanup_error_type=type(exc).__name__, cleanup_error_code=getattr(exc, 'errno', None), status='failed')
            record['operations'] = client.operations
        record['completed_at_utc'] = datetime.now(timezone.utc).isoformat()
        record['setup_wall_seconds_not_benchmark_latency'] = time.monotonic() - started
        output.write_text(json.dumps(record, indent=2, default=str) + '\n')
    print(json.dumps({'status': record['status'], 'platform': args.platform, 'checks': len(record['checks']),
                      'evidence': str(output.relative_to(ROOT)), 'error_type': record.get('error_type'),
                      'error_code': record.get('error_code'), 'cleanup_error': record.get('cleanup_error_type')}, indent=2))
    return 0 if record['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
