"""Retry only the transaction capability check through the correct command API."""

import argparse
from datetime import datetime, timezone
import json
import logging
from pathlib import Path

from check_connection import DEFAULT_CREDENTIALS
from probe_atomic_publication import ROOT, Recorder
from territory_data import digest
from territory_platforms import ClickHouse
from run_correctness import safe_error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--credentials', type=Path, default=DEFAULT_CREDENTIALS)
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    record = {'kind': 'clickhouse_native_transaction_command_probe',
              'started_at_utc': datetime.now(timezone.utc).isoformat(),
              'reason': 'Original query API appended FORMAT Native and produced syntax error 62; that did not establish server transaction support.',
              'source_sha256': {p.name: digest(p) for p in (ROOT / 'scripts').glob('*.py')},
              'events': [], 'status': 'running'}
    rec = Recorder(record, args.credentials)
    client = None
    began = False
    try:
        client = ClickHouse('transaction_support_probe', credentials=args.credentials)
        record['version'] = rec.sql(client, 'writer', 'SELECT version()')
        began = rec.command(client, 'BEGIN TRANSACTION', allow_error=True)
        record['native_begin_succeeded'] = began
        record['status'] = 'completed'
    except Exception as exc:
        record.update(status='failed', error_message=safe_error(exc, args.credentials))
    finally:
        if client:
            if began:
                rec.command(client, 'ROLLBACK', allow_error=True)
            client.close()
        record['completed_at_utc'] = datetime.now(timezone.utc).isoformat()
        output = ROOT / 'results/atomic-publication' / f'{stamp}_clickhouse_transaction_support.json'
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(record, indent=2, default=str) + '\n')
    print(json.dumps({'status': record['status'], 'native_begin_succeeded': record.get('native_begin_succeeded'),
                      'events': record['events'], 'evidence': str(output.relative_to(ROOT))}, indent=2))
    return 0 if record['status'] == 'completed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
