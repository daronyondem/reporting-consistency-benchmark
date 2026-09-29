"""Execute the six predeclared runs; stop on unexpected harness/resource failure."""

from datetime import datetime,timezone
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
ORDER=[('snowflake',1),('clickhouse',1),('clickhouse',2),('snowflake',2),('snowflake',3),('clickhouse',3)]


def main():
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    record={'kind':'publication_performance_matrix','started_at_utc':datetime.now(timezone.utc).isoformat(),
            'order':ORDER,'runs':[],'status':'running'}
    output=ROOT/'results/publication-performance'/f'{stamp}_matrix.json'
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(record,indent=2)+'\n')
    for platform,rep in ORDER:
        prefix=f'pubperf_{stamp.lower()}_{platform[:2]}{rep}'
        command=[sys.executable,str(ROOT/'scripts/run_publication_performance.py'),
                 '--platform',platform,'--repetition',str(rep),'--prefix',prefix]
        started=datetime.now(timezone.utc).isoformat()
        print(json.dumps({'event':'matrix_run_start','platform':platform,'repetition':rep,'prefix':prefix}),flush=True)
        try:
            result=subprocess.run(command,cwd=ROOT,timeout=660)
            code=result.returncode
        except subprocess.TimeoutExpired:
            code=124
            if platform=='snowflake':
                from territory_platforms import Snowflake
                from run_correctness import safe_error
                try:
                    cleanup=Snowflake('matrix_timeout_cleanup')
                    cleanup.close()
                    record['timeout_cleanup']=cleanup.cleanup_snapshot
                except Exception as exc:
                    record['timeout_cleanup_error']=safe_error(exc)
        record['runs'].append({'platform':platform,'repetition':rep,'prefix':prefix,
                               'started_at_utc':started,'completed_at_utc':datetime.now(timezone.utc).isoformat(),
                               'exit_code':code})
        output.write_text(json.dumps(record,indent=2)+'\n')
        if code:
            record['status']='stopped_after_failure'
            break
    else:record['status']='completed'
    record['completed_at_utc']=datetime.now(timezone.utc).isoformat()
    output.write_text(json.dumps(record,indent=2)+'\n')
    print(json.dumps({'event':'matrix_complete','status':record['status'],'evidence':str(output.relative_to(ROOT))}),flush=True)
    return 0 if record['status']=='completed' else 1


if __name__=='__main__':raise SystemExit(main())
