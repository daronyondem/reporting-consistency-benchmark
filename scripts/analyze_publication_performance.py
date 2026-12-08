"""Recompute all six run outcomes and produce a measured-results report without hidden runs."""

import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import statistics

from run_publication_performance import summarize
from run_feasibility import percentile
from territory_data import digest

ROOT=Path(__file__).resolve().parents[1]


def ms(n):return f'{1000*n:.1f}' if n is not None else 'unavailable'
def sec(n):return f'{n:.3f}' if n is not None else 'unavailable'


def analyze(matrix_path):
    matrix=json.loads(matrix_path.read_text())
    if matrix['status']!='completed':raise ValueError('Matrix is incomplete; do not generate a six-run conclusion')
    candidates=[]
    for p in (ROOT/'results/publication-performance').glob('*_r[123].json'):
        d=json.loads(p.read_text())
        if d.get('kind')=='coherent_report_performance_v1':candidates.append((p,d))
    runs=[]
    for item in matrix['runs']:
        matches=[(p,d) for p,d in candidates if d['prefix']==item['prefix']]
        if len(matches)!=1:raise ValueError('Expected exactly one retained result per matrix run')
        p,d=matches[0]
        if d['status']!='completed':raise ValueError('An included run failed')
        recomputed=summarize(d['requests'],d['updates'])
        if recomputed!=d['summary']:raise AssertionError('Raw events do not reproduce the recorded summary')
        runs.append((p,d))
    if len(runs)!=6:raise ValueError('Exactly six runs required')
    critical=['publication_workload.py','run_publication_performance.py','territory_platforms.py',
              'territory_data.py','run_correctness.py','run_feasibility.py','probe_atomic_publication.py']
    for name in critical:
        if len({d['source_sha256'][name] for _,d in runs})!=1:raise AssertionError('Timed implementation changed: '+name)
    for key in ('protocol_sha256','oracle_sha256','lockfile_sha256'):
        if len({d[key] for _,d in runs})!=1:raise AssertionError('Input/protocol/environment hashes differ')
    for rep in (1,2,3):
        paired=[d for _,d in runs if d['repetition']==rep]
        if paired[0]['territory_permutation']!=paired[1]['territory_permutation']:
            raise AssertionError('Paired request parameter sequences differ')
    result={'kind':'publication_performance_analysis','generated_at_utc':datetime.now(timezone.utc).isoformat(),
            'matrix':str(matrix_path.relative_to(ROOT)),'matrix_sha256':digest(matrix_path),
            'evidence':[{'path':str(p.relative_to(ROOT)),'sha256':digest(p)} for p,_ in runs],
            'implementation_hashes_verified_equal':critical,'platforms':{},'per_run':[]}
    for platform in ('snowflake','clickhouse'):
        group=[d for _,d in runs if d['platform']==platform]
        requests=[r for d in group for r in d['requests']]
        done=[r for r in requests if r['status']=='ok']
        latencies=[r['response_from_schedule_seconds'] for r in done]
        publications=[u for d in group for u in d['updates'] if not u['fail']]
        result['platforms'][platform]={
            'runs':len(group),'offered':len(requests),'completed':len(done),
            'qualifying':sum(r['qualifying'] for r in requests),
            'errors':sum(d['summary']['errors'] for d in group),'drops':sum(d['summary']['drops'] for d in group),
            'incorrect':sum(d['summary']['incorrect_completed'] for d in group),
            'stale':sum(d['summary']['stale_completed'] for d in group),
            'pooled_p50_seconds':percentile(latencies,.5),'pooled_p95_seconds':percentile(latencies,.95),
            'median_of_run_medians_seconds':statistics.median(d['summary']['p50_seconds'] for d in group),
            'per_run_p50_seconds':[d['summary']['p50_seconds'] for d in group],
            'per_run_p95_seconds':[d['summary']['p95_seconds'] for d in group],
            'successful_refreshes':sum(u['status']=='published' for u in publications),
            'refreshes_within_30s':sum(u['freshness_target_passed'] for u in publications),
            'publication_confirmation_seconds':[u['two_consecutive_current_observed_within_seconds'] for u in publications],
            'publication_confirmation_median_seconds':statistics.median(u['two_consecutive_current_observed_within_seconds'] for u in publications),
            'publication_confirmation_max_seconds':max(u['two_consecutive_current_observed_within_seconds'] for u in publications),
            'update_ack_median_seconds':statistics.median(u['acknowledgment_seconds'] for u in publications),
            'failed_attempts_aborted':sum(u['status']=='aborted_expected' for d in group for u in d['updates'] if u['fail']),
            'failed_attempt_to_retry_confirmation_seconds':[d['summary']['failed_submission_to_retry_confirmation_seconds'] for d in group],
            'client_cpu_seconds':[d['client_process_cpu_seconds'] for d in group],
            'max_scheduler_lag_seconds':max(d['summary']['max_scheduler_lag_seconds'] for d in group),
            'all_contracts_passed':all(d['summary']['contract_passed'] for d in group),
            'shapes':{},'phases':{}}
        for family in ('all_territories','one_territory'):
            subset=[r for r in done if r['family']==family]
            result['platforms'][platform]['shapes'][family]={
                'completed':len(subset),'p50_seconds':percentile([r['response_from_schedule_seconds'] for r in subset],.5),
                'p95_seconds':percentile([r['response_from_schedule_seconds'] for r in subset],.95)}
        for phase,lo,hi in [('baseline',0,60),('normal_changes',60,180),('failure_retry',180,220),('later',220,300)]:
            subset=[r for r in done if lo<=r['scheduled_seconds']<hi]
            result['platforms'][platform]['phases'][phase]={
                'completed':len(subset),'p50_seconds':percentile([r['response_from_schedule_seconds'] for r in subset],.5),
                'p95_seconds':percentile([r['response_from_schedule_seconds'] for r in subset],.95)}
    for p,d in runs:
        result['per_run'].append({'platform':d['platform'],'repetition':d['repetition'],'summary':d['summary'],
                                  'updates':d['updates'],'evidence':str(p.relative_to(ROOT)),
                                  'timed_started_at_utc':d['timed_started_at_utc'],
                                  'timed_completed_at_utc':d['timed_completed_at_utc'],
                                  'storage_before':d['storage_before'],'storage_after':d['storage_after']})
    sf,ch=result['platforms']['snowflake'],result['platforms']['clickhouse']
    result['paired_comparison']={
        'snowflake_lower_median_pairs':sum(sf['per_run_p50_seconds'][i]<ch['per_run_p50_seconds'][i] for i in range(3)),
        'snowflake_lower_p95_pairs':sum(sf['per_run_p95_seconds'][i]<ch['per_run_p95_seconds'][i] for i in range(3)),
        'snowflake_pooled_median_reduction_fraction':1-sf['pooled_p50_seconds']/ch['pooled_p50_seconds']}
    # A continuous-serving model allocates exactly the declared 900 seconds. Do not
    # round each nearly-300s floating-point observation into a fresh billing interval.
    price_path=ROOT/'results/publication-performance/public-list-price-research-20260929.json'
    prices=json.loads(price_path.read_text())
    sf_rate=prices['snowflake']['modeled_compute_usd_per_hour']
    ch_rate=4*.39030
    result['compute_cost_model']={'scope':'900 seconds of warm continuous serving; compute only; not account invoices or all-in workload cost',
                                  'price_evidence_sha256':digest(price_path),'clickhouse_plan_status':prices['clickhouse']['account_plan'],
                                  'snowflake_rate_usd_per_hour':sf_rate,
                                  'clickhouse_enterprise_scenario_rate_usd_per_hour':ch_rate,
                                  'snowflake_usd':sf_rate*.25,
                                  'clickhouse_enterprise_scenario_usd':ch_rate*.25,
                                  'snowflake_usd_per_1000_qualifying':sf_rate*.25/sf['qualifying']*1000 if sf['qualifying'] else None,
                                  'clickhouse_enterprise_scenario_usd_per_1000_qualifying':ch_rate*.25/ch['qualifying']*1000 if ch['qualifying'] else None}
    output=ROOT/'results/publication-performance/analysis-v1.json'
    output.write_text(json.dumps(result,indent=2)+'\n')
    lines=['# Coherent reporting: three-run performance results','',
           'Measured on September 29, 2026 UTC (September 28 Pacific). All six predeclared runs are included. '
           'The timed implementation, protocol, input oracle and locked runtime dependency hashes match across runs. '
           'Paired request parameter sequences also match. Analysis and telemetry utilities were added during execution '
           'but the code used by the timed workload did not change.','',
           '## Customer requirement and tested implementations','',
           'A territory reassignment changes customer ownership and sales quotas. Reports must show a coherent '
           'published state, exclude failed changes, and adopt each successful change within 30 s. At least 95% of '
           'offered requests must return correct, sufficiently fresh data within 2 s. These are declared experimental '
           'targets, not a production SLA supplied by a customer.','',
           'Snowflake: native transaction with explicit rollback. ClickHouse: append-only version histories, a '
           'publication ledger, a committed-version lookup before each report and sequential-consistency reads. '
           'The entire two-call ClickHouse report path is timed. This is a comparison of these designs; cached '
           'publication metadata, single-table/block publication and other designs were not evaluated.','',
           'Existing 1M immutable sales, 100k customers, 100 territories. Three 300 s runs/platform, 2 report arrivals/s, '
           'four readers and one writer. Equal mix of all-territory and single-territory reports. Four successful '
           'publications and one controlled invalid-column failure followed by a retry in every run. Data warm; '
           'result caches off; fresh isolated dimensions each run. Standard Gen2 XS Snowflake and fixed '
           'ClickHouse 2 × 16 GiB / 4 vCPU replicas; these are not asserted to have equivalent hardware.','',
           '## All measured runs','',
           '| Platform / repetition | Correct, fresh, on time / offered | Median ms | p95 ms | Incorrect / stale | Errors / drops | Contract |',
           '|---|---:|---:|---:|---:|---:|---|']
    for _,d in runs:
        s=d['summary']
        lines.append(f"| {d['platform']} {d['repetition']} | {s['qualifying']}/{s['offered']} | {ms(s['p50_seconds'])} | {ms(s['p95_seconds'])} | {s['incorrect_completed']}/{s['stale_completed']} | {s['errors']}/{s['drops']} | {'Pass' if s['contract_passed'] else 'Fail'} |")
    lines+=['','Nearest-rank descriptive percentiles include scheduling delay and completed request transfer/parsing. '
            'Drops/errors are retained in the offered-work denominator. Three runs provide replication but do not '
            'establish production-tail estimates, p99, or a broad statistical guarantee.','',
            '## Pooled observations, with per-run results retained above','',
            '| Metric | Snowflake | ClickHouse |','|---|---:|---:|',
            f"| Correct, fresh and timely | {sf['qualifying']}/{sf['offered']} | {ch['qualifying']}/{ch['offered']} |",
            f"| Median response | {ms(sf['pooled_p50_seconds'])}ms | {ms(ch['pooled_p50_seconds'])}ms |",
            f"| p95 response | {ms(sf['pooled_p95_seconds'])}ms | {ms(ch['pooled_p95_seconds'])}ms |",
            f"| Successful refreshes confirmed within 30 s | {sf['refreshes_within_30s']}/12 | {ch['refreshes_within_30s']}/12 |",
            f"| Median two-report publication confirmation | {sec(sf['publication_confirmation_median_seconds'])}s | {sec(ch['publication_confirmation_median_seconds'])}s |",
            f"| Slowest observed publication confirmation | {sec(sf['publication_confirmation_max_seconds'])}s | {sec(ch['publication_confirmation_max_seconds'])}s |",
            f"| Failed attempts excluded | {sf['failed_attempts_aborted']}/3 | {ch['failed_attempts_aborted']}/3 |",'',
            f"Snowflake had the lower median in {result['paired_comparison']['snowflake_lower_median_pairs']}/3 paired repetitions "
            f"and the lower p95 in {result['paired_comparison']['snowflake_lower_p95_pairs']}/3. "
            'Report typical responses, slower responses and publication times separately; do not declare an overall '
            'performance winner from one selected metric. The client is a Mac in Washington reaching AWS us-east-1. '
            'Round trips and connector behavior are part of this measured application path, not proof of relative '
            'database-engine speed.','',
            'Publication figures are observational upper bounds from 1 Hz primary reports and two consecutive '
            'confirmations. They are not exact commit or visibility latencies. Failed-attempt-to-retry confirmation '
            'also includes the deliberately scheduled 10 s retry interval; correct old reports remained allowed during '
            'that period, so it is not an outage-duration metric.','',
            '![Coherent territory and quota reports across all three repetitions](figures/coherent-report-performance-v1.svg)','',
            '## Query shape and phase detail','',
            '| Shape | Snowflake median / p95 ms | ClickHouse median / p95 ms |','|---|---:|---:|']
    for shape in ('all_territories','one_territory'):
        a,b=sf['shapes'][shape],ch['shapes'][shape]
        lines.append(f"| {shape} | {ms(a['p50_seconds'])} / {ms(a['p95_seconds'])} | {ms(b['p50_seconds'])} / {ms(b['p95_seconds'])} |")
    lines+=['','| Phase, both shapes | Snowflake median / p95 ms | ClickHouse median / p95 ms |','|---|---:|---:|']
    for phase in ('baseline','normal_changes','failure_retry','later'):
        a,b=sf['phases'][phase],ch['phases'][phase]
        lines.append(f"| {phase} | {ms(a['p50_seconds'])} / {ms(a['p95_seconds'])} | {ms(b['p50_seconds'])} / {ms(b['p95_seconds'])} |")
    model=result['compute_cost_model']
    lines+=['','## Cost: a limited compute model, not an all-in bill','',
            'The current Snowflake consumption table prices AWS Gen2 XS at 1.35 credits/h and Enterprise '
            'us-east-1 at $3/credit: **$4.05/h**. ClickHouse publicly lists Enterprise default-profile compute '
            'at $0.39030 per 8 GiB unit-hour; the configured 32 GiB across both replicas is 4 units: **$1.5612/h**. '
            'The ClickHouse account plan/rate is not verified here, so its figure is explicitly an Enterprise '
            'price scenario, not the trial account invoice.','',
            '| Warm serving compute model | Snowflake Enterprise Gen2 XS | ClickHouse Enterprise rate scenario |',
            '|---|---:|---:|',
            f"| 900 s declared report-serving windows | ${model['snowflake_usd']:.4f} | ${model['clickhouse_enterprise_scenario_usd']:.4f} |",
            f"| Per 1,000 qualifying reports | ${model['snowflake_usd_per_1000_qualifying']:.4f} | ${model['clickhouse_enterprise_scenario_usd_per_1000_qualifying']:.4f} |",'',
            'This allocates continuous already-running capacity to the declared windows; it does not round each '
            '300-second sample into a separately resumed service. Queries, writes and publication work within the '
            'window share that compute allocation. Loading, warmup, final validation, telemetry, alternating-vendor '
            'idle gaps and retained experiment tables belong to total experiment consumption and are additional. '
            'Cloud-services adjustments, actual average storage/backups, transfer and applicable account rates '
            'are not fully reconciled. Do not label this table total workload cost or TCO. Trial credits cover '
            'consumption but do not make economic cost zero.','',
            'Current ClickHouse calculator source still contains Basic/Scale compute entries with descriptions '
            'ending 2026-08-11. They were preserved as research evidence but not used as verified current rates. '
            'The Enterprise entry is also corroborated by the vendor pricing.md endpoint.','',
            'Sources: [Snowflake consumption table, effective 2026-09-25](https://www.snowflake.com/legal/creditconsumptiontable/), '
            '[ClickHouse pricing](https://clickhouse.com/pricing), '
            '[ClickHouse machine-readable pricing](https://clickhouse.com/pricing.md), '
            '[saved rate evidence](../results/publication-performance/public-list-price-research-20260929.json).','',
            '## Interpretation and limits','',
            'The earlier Snowflake advantage remains native atomic multi-table publication and explicit rollback '
            'with ordinary report joins. This stage adds measured application response, publication and retry '
            'behavior for two coherent implementations. It does not turn absence of observed errors into a '
            'production reliability guarantee. No crashes, partitions, ambiguous commits or multiple writers were tested.','',
            'No sizing search, saturation test, long-term compaction/retention study, same-region load generator '
            'or exhaustive vendor tuning was performed. Smaller/larger services or alternative publication designs '
            'can change the tradeoffs. The deliberate failure schedule is not an estimated customer failure rate. '
            'The native feature difference does not itself establish lower engineering cost, and no engineer-hour '
            'or outage-dollar savings were fabricated.','',
            '## Evidence and reproduction','',
            '- [Frozen protocol](correct-report-performance-protocol-v1.md).',
            '- [Analysis JSON](../results/publication-performance/analysis-v1.json) includes every run, source hashes and recalculated metrics.',
            '- [Analysis code](../scripts/analyze_publication_performance.py).',
            '- [Matrix runner](../scripts/run_publication_matrix.py); each execution creates fresh isolated prefixes and consumes trial credits.',
            '- Post-matrix telemetry reconciliation appears below. Billing snapshots and cleanup are detailed in the [cost ledger](cost-ledger.md).','']
    for p,d in runs:lines.append(f"- [{d['platform']} repetition {d['repetition']}](../{p.relative_to(ROOT)}) — {d['timed_started_at_utc']} to {d['timed_completed_at_utc']}.")
    report=ROOT/'docs/coherent-report-performance-results-v1.md'
    report.write_text('\n'.join(lines)+'\n')
    print(json.dumps({'report':str(report.relative_to(ROOT)),'analysis':str(output.relative_to(ROOT)),
                      'platforms':{k:{a:v for a,v in d.items() if a in ('qualifying','offered','pooled_p50_seconds','pooled_p95_seconds','publication_confirmation_median_seconds','all_contracts_passed')} for k,d in result['platforms'].items()},
                      'paired':result['paired_comparison']},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--matrix',type=Path,required=True)
    a=p.parse_args();analyze(a.matrix.resolve())
