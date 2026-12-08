"""Matched 300-second correctness/error-rate workload for all four suite configurations."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
from queue import Queue
import random
import subprocess
import threading
import time

from check_connection import DEFAULT_CREDENTIALS, git_commit
from publication_workload import CHANGES, references
from consistency_suite_workload import MODES, ConsistencyWorkload
from consistency_metrics import summarize_suite
from run_publication_performance import expected_rows, classify_result
from run_correctness import safe_error
from run_feasibility import percentile
from territory_data import digest, normalize, result_digest, rows

ROOT = Path(__file__).resolve().parents[1]
DURATION, RATE, WORKERS = 300, 2, 4
FRESHNESS_SECONDS, RESPONSE_SECONDS = 30, 2


def run(mode, repetition, prefix, directory, credentials=DEFAULT_CREDENTIALS):
    platform = MODES[mode]
    logging.disable(logging.CRITICAL)
    directory=Path(directory)
    manifest, expected, facts=references(directory)
    changes=list(rows(directory/'changes_10.csv.gz'))
    sentinel=None  # This suite retries the exact same business payload.
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    run_id=f'consistency_suite_{mode}_r{repetition}_{stamp}'
    path=ROOT/'results/consistency-suite'/f'{stamp}_{mode}_r{repetition}.json'
    path.parent.mkdir(parents=True,exist_ok=True)
    journal=path.with_suffix('.jsonl').open('x')
    journal_lock=threading.Lock()
    def event(kind,payload):
        with journal_lock:
            journal.write(json.dumps({'kind':kind,**payload},default=str)+'\n')
            journal.flush()
    record={'kind':'consistency_suite_v1','mode':mode,'status':'running','platform':platform,
            'repetition':repetition,'prefix':prefix,'run_id':run_id,
            'started_at_utc':datetime.now(timezone.utc).isoformat(),'manifest':manifest,
            'protocol_sha256':digest(ROOT/'docs/consistency-suite-protocol-v1.md'),
            'source_sha256':{p.name:digest(p) for p in (ROOT/'scripts').glob('*.py')},
            'oracle_sha256':digest(directory/'expected.json'),'lockfile_sha256':digest(ROOT/'uv.lock'),
            'git_commit':git_commit(ROOT),
            'failed_batch_matches_retry_payload':True,'expected':expected,'requests':[],
            'updates':[dict(c) for c in CHANGES],
            'settings':{'duration_seconds':DURATION,'rate':RATE,'readers':WORKERS,
                        'freshness_seconds':FRESHNESS_SECONDS,'response_seconds':RESPONSE_SECONDS,
                        'max_scheduler_lag_seconds':.25}}
    event('run_start',{'run_id':run_id,'started_at_utc':record['started_at_utc']})
    start=time.monotonic()
    writer=None
    clients=[]
    reader_executor=writer_executor=None
    failure=threading.Event()
    try:
        writer=ConsistencyWorkload(mode,prefix,run_id,credentials=credentials)
        if platform=='snowflake':
            record['monitor_before']=writer.db.execute("SHOW RESOURCE MONITORS LIKE 'BENCHMARK_PILOT_MONITOR'")
            if not record['monitor_before'] or float(record['monitor_before'][0][2])>=2:
                raise RuntimeError('Two-credit preflight guard reached or monitor unavailable')
        if normalize(writer.db.execute(f'SELECT COUNT(*),SUM(revenue_cents) FROM {writer.sales}')) != facts:
            raise AssertionError('Original fact table does not match oracle')
        writer.setup(directory)
        record['configuration']=writer.snapshot()
        record['storage_before']=writer.storage_snapshot()
        # Create one at a time so any partial connection failure still closes prior clients.
        for _ in range(WORKERS):
            client=ConsistencyWorkload(mode,prefix,run_id,reader=True,credentials=credentials)
            clients.append(client)
            for territory in (None,1):
                actual,_=client.report(territory)
                if actual!=expected_rows(expected,1,territory):
                    raise AssertionError('Reader baseline/warmup mismatch')
        territories=list(range(1,101))
        random.Random(20260928+repetition).shuffle(territories)
        record['territory_permutation']=territories
        pool=Queue()
        for c in clients:pool.put(c)
        capacity=threading.BoundedSemaphore(WORKERS)
        reader_executor=ThreadPoolExecutor(max_workers=WORKERS)
        writer_executor=ThreadPoolExecutor(max_workers=1)
        futures=[]
        update_futures=[]
        base=time.monotonic()
        cpu=time.process_time()
        record['timed_started_at_utc']=datetime.now(timezone.utc).isoformat()
        record['setup_seconds']=base-start
        event('timed_start',{'at_utc':record['timed_started_at_utc']})
        print(json.dumps({'event':'timed_start','mode':mode,'platform':platform,'repetition':repetition,'run_id':run_id}),flush=True)

        def request(item):
            client=pool.get()
            op_start=len(client.db.operations)
            item['actual_start_seconds']=time.monotonic()-base
            try:
                actual,pinned=client.report(item['territory'])
                item['completed_seconds']=time.monotonic()-base
                version=classify_result(actual,expected,item['territory'])
                item.update(status='ok',observed_version=version,result_sha256=result_digest(actual),
                            row_count=len(actual),pinned_versions=pinned,
                            payload_quota_versions=sorted({r[-1] for r in actual if len(r)==5}))
                if version is None:item['actual']=actual
            except Exception as exc:
                item.update(status='error',completed_seconds=time.monotonic()-base,error_message=safe_error(exc,credentials))
            finally:
                item['query_ids']=[op.get('query_id') for op in client.db.operations[op_start:] if op.get('query_id')]
                item['response_seconds']=item['completed_seconds']-item['actual_start_seconds']
                item['response_from_schedule_seconds']=item['completed_seconds']-item['scheduled_seconds']
                event('request',item)
                pool.put(client)
                capacity.release()

        def change(item):
            item['submitted_seconds']=time.monotonic()-base
            item['scheduler_delay_seconds']=item['submitted_seconds']-item['scheduled_seconds']
            event('update_start',item)
            try:
                item.update(writer.update(item,changes,sentinel))
            except Exception as exc:
                item.update(status='unexpected_error',error_message=safe_error(exc,credentials))
                failure.set()
            finally:
                item['completed_seconds']=time.monotonic()-base
                item['acknowledgment_seconds']=item['completed_seconds']-item['submitted_seconds']
                event('update_complete',item)
                print(json.dumps({'event':'update','mode':mode,'platform':platform,'repetition':repetition,
                                  'version':item['version'],'status':item['status'],
                                  'seconds':round(item['acknowledgment_seconds'],3)}),flush=True)

        by_slot={int(u['scheduled_seconds']*RATE):u for u in record['updates']}
        for i in range(DURATION*RATE):
            scheduled=i/RATE
            time.sleep(max(0,base+scheduled-time.monotonic()))
            if time.monotonic()-start>600:raise TimeoutError('Ten-minute run guard reached')
            if failure.is_set():raise RuntimeError('Unexpected writer failure; matrix stops')
            if i in by_slot:
                if update_futures and not update_futures[-1].done():
                    raise RuntimeError('Writer overlapped the next scheduled update')
                update_futures.append(writer_executor.submit(change,by_slot[i]))
            lag=time.monotonic()-base-scheduled
            territory=None if i%2==0 else territories[(i//2)%100]
            item={'sequence':i,'family':'all_territories' if territory is None else 'one_territory',
                  'territory':territory,'scheduled_seconds':scheduled,'scheduler_delay_seconds':lag}
            record['requests'].append(item)
            if lag>.25:
                item.update(status='dropped',reason='scheduler_late');event('request',item)
            elif not capacity.acquire(blocking=False):
                item.update(status='dropped',reason='readers_busy');event('request',item)
            else:futures.append(reader_executor.submit(request,item))
            if i and i%(30*RATE)==0:
                print(json.dumps({'event':'progress','mode':mode,'platform':platform,'repetition':repetition,
                                  'elapsed_seconds':scheduled,'offered':len(record['requests']),
                                  'completed':sum(r.get('status')=='ok' for r in record['requests'])}),flush=True)
        for f in futures+update_futures:f.result()
        time.sleep(max(0,base+DURATION-time.monotonic()))
        record['timed_wall_seconds']=time.monotonic()-base
        record['client_process_cpu_seconds']=time.process_time()-cpu
        record['timed_completed_at_utc']=datetime.now(timezone.utc).isoformat()
        event('timed_end',{'at_utc':record['timed_completed_at_utc'],'wall_seconds':record['timed_wall_seconds']})
        record['summary']=summarize_suite(record['requests'],record['updates'])
        actual,_=clients[0].report()
        record['final_validation']={'matches_expected_version_6':actual==expected[6],
                                    'observed_version':classify_result(actual,expected,None),
                                    'result_sha256':result_digest(actual),'actual':actual}
        # An incorrect direct/control result is an experimental outcome, not a harness crash.
        if normalize(writer.db.execute(f'SELECT COUNT(*),SUM(revenue_cents) FROM {writer.sales}')) != facts:
            raise AssertionError('Fact conservation failed')
        record['storage_after']=writer.storage_snapshot()
        record['status']='completed'
    except Exception as exc:
        record.update(status='failed',error_type=type(exc).__name__,error_message=safe_error(exc,credentials))
    finally:
        for executor in (reader_executor,writer_executor):
            if executor:executor.shutdown(wait=True)
        for c in clients:
            try:c.close()
            except Exception as exc:record.setdefault('cleanup_errors',[]).append(safe_error(exc,credentials))
        if writer:
            try:
                writer.close()
                record['cleanup_snapshot']=getattr(writer.db,'cleanup_snapshot',None)
            except Exception as exc:record.setdefault('cleanup_errors',[]).append(safe_error(exc,credentials))
            record['writer_operations']=writer.db.operations
        record['reader_operations']=[c.db.operations for c in clients]
        if record.get('cleanup_errors'):record['status']='failed'
        record['completed_at_utc']=datetime.now(timezone.utc).isoformat()
        record['total_wall_seconds']=time.monotonic()-start
        event('run_end',{'status':record['status'],'at_utc':record['completed_at_utc']})
        journal.close()
        path.write_text(json.dumps(record,indent=2,default=str)+'\n')
    print(json.dumps({'event':'run_complete','mode':mode,'platform':platform,'repetition':repetition,'status':record['status'],
                      'evidence':str(path.relative_to(ROOT)),'summary':record.get('summary'),
                      'error':record.get('error_message'),'cleanup_errors':record.get('cleanup_errors')},indent=2),flush=True)
    return record,path


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode',choices=MODES,required=True)
    p.add_argument('--repetition',type=int,choices=[1,2,3],required=True)
    p.add_argument('--prefix',required=True)
    p.add_argument('--data',type=Path,default=ROOT/'data/territory_1m_v1')
    p.add_argument('--credentials',type=Path,default=DEFAULT_CREDENTIALS)
    a=p.parse_args()
    record,_=run(a.mode,a.repetition,a.prefix,a.data,a.credentials)
    raise SystemExit(0 if record['status']=='completed' else 1)
