"""Match timed statements and injected failures to post-matrix server histories."""

import argparse
import json
from pathlib import Path
import statistics

from consistency_suite_workload import MODES
from territory_data import digest

ROOT=Path(__file__).resolve().parents[1]


def rows(query):
    return [dict(zip([c.lower() for c in query['columns']], r)) for r in query.get('rows',[])]


def main(paths):
    analysis=json.loads((ROOT/'results/consistency-suite/analysis-v1.json').read_text())
    evidence={}
    for p in paths:
        raw=json.loads(p.read_text())
        if raw['platform'] in evidence:raise ValueError('One history capture per platform required')
        evidence[raw['platform']]={'path':p,'raw':raw,
            'queries':{q['name']:q for q in raw['queries']}}
    if set(evidence)!={'snowflake','clickhouse'}:raise ValueError('Both platforms required')
    output={'kind':'consistency_suite_telemetry_analysis','modes':{},'platforms':{}}
    for platform,e in evidence.items():
        history=e['queries']['query_history']
        if history['status']!='passed':raise ValueError('History unavailable')
        indexed={}
        for r in rows(history):indexed.setdefault(r['query_id'],[]).append(r)
        output['platforms'][platform]={
            'evidence':str(e['path'].resolve().relative_to(ROOT)), 'sha256':digest(e['path']),
            'completed_at_utc':e['raw']['completed_at_utc'],
            'monitor_before':e['raw'].get('monitor_before'),'cleanup':e['raw'].get('cleanup_snapshot'),
            'collection_status':{name:{'status':q['status'],'rows':len(q.get('rows',[])),
                               'error_code':q.get('error_code'),'error_message':q.get('error_message')}
                                 for name,q in e['queries'].items()},
            'billing_rows':{name:rows(q) for name,q in e['queries'].items()
                            if q['status']=='passed' and ('metering' in name or 'usage' in name)}}
        for mode in (m for m in MODES if MODES[m]==platform):
            runs=[json.loads((ROOT/r['evidence']).read_text()) for r in analysis['per_run'] if r['mode']==mode]
            requests=[r for run in runs for r in run['requests']]
            ids=[qid for r in requests for qid in r['query_ids']]
            if len(ids)!=len(set(ids)):raise AssertionError('Client reused statement IDs')
            missing=[qid for qid in ids if qid not in indexed]
            duplicates={qid:len(indexed[qid]) for qid in ids if qid in indexed and len(indexed[qid])!=1}
            item={'timed_reports':len(requests),'timed_statement_ids':len(ids),
                  'matched_statement_ids':len(ids)-len(missing),'missing_statement_ids':missing,
                  'duplicate_history_ids':duplicates,
                  'statements_per_report':sorted({len(r['query_ids']) for r in requests}),
                  'expected_failure_server_matches':[]}
            for run in runs:
                failure=next(u for u in run['updates'] if u['fail'])['injected_error']
                if platform=='snowflake':
                    matches=indexed.get(failure['query_id'],[])
                else:
                    # The server logs the INSERT header, omitting VALUES data.
                    header=failure['sql'].split(' VALUES',1)[0]+' VALUES'
                    matches=[r for r in rows(history) if r['log_comment']==run['run_id']
                             and r['query'].strip()==header and r['exception_code']==16]
                item['expected_failure_server_matches'].append({'repetition':run['repetition'],
                    'matches':len(matches),'query_ids':[r['query_id'] for r in matches],
                    'match_method':'exact query ID' if platform=='snowflake' else 'exact run tag, INSERT header/table and expected exception code; VALUES data omitted in server log',
                    'server_error_codes':[r.get('error_code',r.get('exception_code')) for r in matches]})
            if not missing and not duplicates:
                key='total_elapsed_time' if platform=='snowflake' else 'query_duration_ms'
                item['median_vendor_server_statement_sum_ms']=statistics.median(
                    sum(indexed[qid][0][key] for qid in r['query_ids']) for r in requests)
                item['duration_field']=key
                item['responses_over_two_seconds']=[{
                    'sequence':r['sequence'], 'client_response_seconds':r['response_from_schedule_seconds'],
                    'scheduler_delay_seconds':r['scheduler_delay_seconds'], 'query_ids':r['query_ids'],
                    'vendor_server_statement_sum_ms':sum(indexed[qid][0][key] for qid in r['query_ids'])}
                    for r in requests if r.get('response_from_schedule_seconds',0)>2]
            output['modes'][mode]=item
    path=ROOT/'results/consistency-suite/telemetry-analysis-v1.json'
    path.write_text(json.dumps(output,indent=2)+'\n')
    lines=['## Post-run server reconciliation','',
           '| Configuration | Timed reports | SQL IDs matched | SQL calls/report | Injected failure matches |',
           '|---|---:|---:|---:|---:|']
    for mode,item in output['modes'].items():
        lines.append(f"| {mode} | {item['timed_reports']} | {item['matched_statement_ids']}/{item['timed_statement_ids']} | {', '.join(map(str,item['statements_per_report']))} | {sum(x['matches']==1 for x in item['expected_failure_server_matches'])}/3 |")
    lines+=['','Vendor server-duration boundaries differ. Client response from scheduled arrival is '
        'the common comparison; client minus server time is not purely network latency. '
        'All unavailable billing fields and diagnostics remain in the raw evidence.', '',
        '[Reconciled server and billing evidence](../results/consistency-suite/telemetry-analysis-v1.json).','']
    for mode,item in output['modes'].items():
        for r in item.get('responses_over_two_seconds',[]):
            qids=', '.join(r['query_ids'])
            lines.append(f"- `{mode}` response `{qids}` took {r['client_response_seconds']:.3f} s from scheduled arrival, "
                f"including {r['scheduler_delay_seconds']*1000:.1f} ms scheduler delay. Its vendor server-duration sum was "
                f"{r['vendor_server_statement_sum_ms']} ms. This target miss remains included; the residual is not assigned to a specific cause.")
    p=ROOT/'docs/consistency-suite-results-v1.md'
    p.write_text(p.read_text().split('\n## Post-run server reconciliation')[0].rstrip()+'\n\n'+'\n'.join(lines)+'\n')
    print(json.dumps(output['modes'],indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('telemetry',type=Path,nargs=2)
    main(p.parse_args().telemetry)
