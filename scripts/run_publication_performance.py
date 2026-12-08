"""Three-hundred-second fixed-arrival workload under the frozen coherent-report protocol."""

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
from publication_workload import CHANGES, PublicationWorkload, references
from run_correctness import safe_error
from run_feasibility import percentile
from territory_data import digest, normalize, result_digest, rows

ROOT = Path(__file__).resolve().parents[1]
DURATION, RATE, WORKERS = 300, 2, 4
FRESHNESS_SECONDS, RESPONSE_SECONDS = 30, 2


def expected_rows(expected, version, territory):
    values = expected[version]
    return values if territory is None else [r for r in values if r[0] == territory]


def classify_result(actual, expected, territory):
    versions = {r[-1] for r in actual if len(r)==5}
    if len(versions) != 1:
        return None
    version = next(iter(versions))
    if version not in expected or actual != expected_rows(expected,version,territory):
        return None
    return version


def assess_request(item, updates):
    """Use publication deadlines, not mere payload agreement, to reject stale fast reads."""
    if item.get('status') != 'ok':
        return {'correct':False,'fresh_enough':False,'on_time':False,'qualifying':False}
    version = item.get('observed_version')
    success_targets = [u for u in updates if not u['fail'] and 'submitted_seconds' in u]
    allowed = {1} | {u['version'] for u in success_targets if u['submitted_seconds'] <= item['completed_seconds']}
    required = max([1] + [u['version'] for u in success_targets
                          if u['submitted_seconds'] + FRESHNESS_SECONDS <= item['actual_start_seconds']])
    correct = version is not None and version in allowed
    fresh = correct and version >= required
    on_time = item['response_from_schedule_seconds'] <= RESPONSE_SECONDS
    return {'correct':correct,'fresh_enough':fresh,'on_time':on_time,
            'qualifying':correct and fresh and on_time,'required_version':required}


def publication_bounds(requests, update, next_submission=float('inf')):
    primary = sorted([r for r in requests if r['family']=='all_territories'
                      and r.get('actual_start_seconds',r['scheduled_seconds']) >= update['submitted_seconds']
                      and r.get('actual_start_seconds',r['scheduled_seconds']) < next_submission],
                     key=lambda r:r.get('actual_start_seconds',r['scheduled_seconds']))
    previous = None
    first = bound = None
    for r in primary:
        if r.get('status')=='ok' and r.get('observed_version')==update['version']:
            elapsed=r['completed_seconds']-update['submitted_seconds']
            first=elapsed if first is None else min(first,elapsed)
            if previous is not None and bound is None:
                bound=max(previous['completed_seconds'],r['completed_seconds'])-update['submitted_seconds']
            previous=r
        else:
            previous=None
    regressions = sum(r.get('status')=='ok' and r.get('observed_version')!=update['version']
                      for r in primary if bound is not None and
                      r.get('actual_start_seconds',-1)>=update['submitted_seconds']+bound)
    return {'first_current_observed_within_seconds':first,
            'two_consecutive_current_observed_within_seconds':bound,
            'later_observed_regressions':regressions,'primary_sampling_seconds':1,
            'freshness_target_passed':bound is not None and bound<=FRESHNESS_SECONDS}


def summarize(requests, updates):
    for r in requests:
        r.update(assess_request(r,updates))
    done=[r for r in requests if r.get('status')=='ok']
    result={'offered':len(requests),'completed':len(done),
            'errors':sum(r.get('status')=='error' for r in requests),
            'drops':sum(r.get('status')=='dropped' for r in requests),
            'incorrect_completed':sum(not r['correct'] for r in done),
            'stale_completed':sum(r['correct'] and not r['fresh_enough'] for r in done),
            'on_time':sum(r['on_time'] for r in requests),
            'qualifying':sum(r['qualifying'] for r in requests),
            'p50_seconds':percentile([r['response_from_schedule_seconds'] for r in done],.5),
            'p95_seconds':percentile([r['response_from_schedule_seconds'] for r in done],.95),
            'max_scheduler_lag_seconds':max((r['scheduler_delay_seconds'] for r in requests),default=0),
            'by_family_phase':{}}
    for family in ('all_territories','one_territory'):
        for phase,lo,hi in [('baseline',0,60),('normal_changes',60,180),('failure_retry',180,220),('later',220,300)]:
            subset=[r for r in requests if r['family']==family and lo<=r['scheduled_seconds']<hi]
            durations=[r['response_from_schedule_seconds'] for r in subset if r.get('status')=='ok']
            result['by_family_phase'][family+':'+phase]={
                'offered':len(subset),'completed':len(durations),
                'qualifying':sum(r['qualifying'] for r in subset),
                'p50_seconds':percentile(durations,.5),'p95_seconds':percentile(durations,.95)}
    successful=[u for u in updates if not u['fail']]
    for i,u in enumerate(successful):
        if 'submitted_seconds' not in u:
            u['freshness_target_passed']=False
            continue
        following=successful[i+1].get('submitted_seconds',float('inf')) if i+1<len(successful) else float('inf')
        u.update(publication_bounds(requests,u,following))
    failed=next((u for u in updates if u['fail']),{})
    retry=next((u for u in updates if u['version']==5),{})
    if retry.get('two_consecutive_current_observed_within_seconds') is not None and 'submitted_seconds' in failed:
        result['failed_submission_to_retry_confirmation_seconds']=retry['submitted_seconds'] + retry['two_consecutive_current_observed_within_seconds'] - failed['submitted_seconds']
    result['contract_passed']=(len(requests)==DURATION*RATE and result['incorrect_completed']==0
                               and result['stale_completed']==0
                               and result['qualifying']>=.95*len(requests)
                               and all(u.get('status')=='published' and u.get('freshness_target_passed') for u in successful)
                               and failed.get('status')=='aborted_expected')
    return result


def run(platform, repetition, prefix, directory, credentials=DEFAULT_CREDENTIALS):
    logging.disable(logging.CRITICAL)
    directory=Path(directory)
    manifest, expected, facts=references(directory)
    changes=list(rows(directory/'changes_10.csv.gz'))
    changed={c for c,_ in changes}
    sentinel=next(c for _,c,_,_ in rows(directory/'sales.csv.gz') if c not in changed)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    run_id=f'publication_perf_r{repetition}_{platform}_{stamp}'
    path=ROOT/'results/publication-performance'/f'{stamp}_{platform}_r{repetition}.json'
    path.parent.mkdir(parents=True,exist_ok=True)
    journal=path.with_suffix('.jsonl').open('x')
    journal_lock=threading.Lock()
    def event(kind,payload):
        with journal_lock:
            journal.write(json.dumps({'kind':kind,**payload},default=str)+'\n')
            journal.flush()
    record={'kind':'coherent_report_performance_v1','status':'running','platform':platform,
            'repetition':repetition,'prefix':prefix,'run_id':run_id,
            'started_at_utc':datetime.now(timezone.utc).isoformat(),'manifest':manifest,
            'protocol_sha256':digest(ROOT/'docs/correct-report-performance-protocol-v1.md'),
            'source_sha256':{p.name:digest(p) for p in (ROOT/'scripts').glob('*.py')},
            'oracle_sha256':digest(directory/'expected.json'),'lockfile_sha256':digest(ROOT/'uv.lock'),
            'git_commit':git_commit(ROOT),
            'sentinel_customer_id':sentinel,'expected':expected,'requests':[],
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
        writer=PublicationWorkload(platform,prefix,run_id,credentials=credentials)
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
            client=PublicationWorkload(platform,prefix,run_id,reader=True,credentials=credentials)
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
        print(json.dumps({'event':'timed_start','platform':platform,'repetition':repetition,'run_id':run_id}),flush=True)

        def request(item):
            client=pool.get()
            op_start=len(client.db.operations)
            item['actual_start_seconds']=time.monotonic()-base
            try:
                actual,pinned=client.report(item['territory'])
                item['completed_seconds']=time.monotonic()-base
                version=classify_result(actual,expected,item['territory'])
                item.update(status='ok',observed_version=version,result_sha256=result_digest(actual),
                            row_count=len(actual),pinned_versions=pinned)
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
                print(json.dumps({'event':'update','platform':platform,'repetition':repetition,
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
                print(json.dumps({'event':'progress','platform':platform,'repetition':repetition,
                                  'elapsed_seconds':scheduled,'offered':len(record['requests']),
                                  'completed':sum(r.get('status')=='ok' for r in record['requests'])}),flush=True)
        for f in futures+update_futures:f.result()
        time.sleep(max(0,base+DURATION-time.monotonic()))
        record['timed_wall_seconds']=time.monotonic()-base
        record['client_process_cpu_seconds']=time.process_time()-cpu
        record['timed_completed_at_utc']=datetime.now(timezone.utc).isoformat()
        event('timed_end',{'at_utc':record['timed_completed_at_utc'],'wall_seconds':record['timed_wall_seconds']})
        record['summary']=summarize(record['requests'],record['updates'])
        actual,_=clients[0].report()
        if actual!=expected[6]:raise AssertionError('Final complete report mismatch')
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
    print(json.dumps({'event':'run_complete','platform':platform,'repetition':repetition,'status':record['status'],
                      'evidence':str(path.relative_to(ROOT)),'summary':record.get('summary'),
                      'error':record.get('error_message'),'cleanup_errors':record.get('cleanup_errors')},indent=2),flush=True)
    return record,path


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--platform',choices=['snowflake','clickhouse'],required=True)
    p.add_argument('--repetition',type=int,choices=[1,2,3],required=True)
    p.add_argument('--prefix',required=True)
    p.add_argument('--data',type=Path,default=ROOT/'data/territory_1m_v1')
    p.add_argument('--credentials',type=Path,default=DEFAULT_CREDENTIALS)
    a=p.parse_args()
    record,_=run(a.platform,a.repetition,a.prefix,a.data,a.credentials)
    raise SystemExit(0 if record['status']=='completed' else 1)
