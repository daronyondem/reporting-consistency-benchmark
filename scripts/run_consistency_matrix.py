"""Run all 12 predeclared configurations; retain correctness failures as results."""

from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
ORDER = [
    ('sf_transaction',1), ('ch_direct',1), ('sf_independent',1), ('ch_publication',1),
    ('ch_publication',2), ('sf_independent',2), ('ch_direct',2), ('sf_transaction',2),
    ('ch_direct',3), ('sf_transaction',3), ('ch_publication',3), ('sf_independent',3),
]


def main():
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    record = {'kind':'consistency_suite_matrix', 'started_at_utc':datetime.now(timezone.utc).isoformat(),
              'order':ORDER, 'runs':[], 'status':'running'}
    output = ROOT/'results/consistency-suite'/f'{stamp}_matrix.json'
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(record,indent=2)+'\n')
    for mode, rep in ORDER:
        prefix = f'csuite_{stamp.lower()}_{mode}_{rep}'
        command = [sys.executable,str(ROOT/'scripts/run_consistency_performance.py'),
                   '--mode',mode,'--repetition',str(rep),'--prefix',prefix]
        started = datetime.now(timezone.utc).isoformat()
        print(json.dumps({'event':'matrix_run_start','mode':mode,'repetition':rep,'prefix':prefix}),flush=True)
        try:
            code = subprocess.run(command,cwd=ROOT,timeout=660).returncode
        except subprocess.TimeoutExpired:
            code = 124
            if mode.startswith('sf_'):
                from territory_platforms import Snowflake
                from run_correctness import safe_error
                try:
                    cleanup = Snowflake('consistency_timeout_cleanup')
                    cleanup.close()
                    record['timeout_cleanup'] = cleanup.cleanup_snapshot
                except Exception as exc:
                    record['timeout_cleanup_error'] = safe_error(exc)
        record['runs'].append({'mode':mode,'repetition':rep,'prefix':prefix,
                               'started_at_utc':started,'completed_at_utc':datetime.now(timezone.utc).isoformat(),
                               'exit_code':code})
        output.write_text(json.dumps(record,indent=2)+'\n')
        if code:
            record['status'] = 'stopped_after_failure'
            break
    else:
        record['status'] = 'completed'
    record['completed_at_utc'] = datetime.now(timezone.utc).isoformat()
    output.write_text(json.dumps(record,indent=2)+'\n')
    print(json.dumps({'event':'matrix_complete','status':record['status'],'evidence':str(output.relative_to(ROOT))}),flush=True)
    return 0 if record['status']=='completed' else 1


if __name__=='__main__':
    raise SystemExit(main())
