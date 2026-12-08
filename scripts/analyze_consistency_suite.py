"""Audit all twelve runs and report errors, recoveries and coordination cost in latency."""

import argparse
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import statistics

from consistency_metrics import PHASES, subset_metrics, summarize_suite
from consistency_suite_workload import MODES
from publication_workload import references
from run_publication_performance import classify_result, expected_rows
from territory_data import digest, result_digest

ROOT = Path(__file__).resolve().parents[1]
LABELS = {'sf_transaction':'Snowflake transaction', 'sf_independent':'Snowflake independent control',
          'ch_direct':'ClickHouse direct', 'ch_publication':'ClickHouse publication'}
DISPLAY = ['sf_transaction','ch_direct','ch_publication','sf_independent']


def business_states(actual, expected, territory):
    signatures = {}
    for name, columns in [('ownership',[0,1,2]), ('quota',[0,3])]:
        values = [[r[i] for i in columns] for r in actual]
        signatures[name] = [state for state,version in [(0,1),(1,2)]
                            if values == [[r[i] for i in columns]
                              for r in expected_rows(expected,version,territory)]]
    return signatures


def audited_runs(matrix_path):
    matrix = json.loads(matrix_path.read_text())
    if matrix['status']!='completed' or len(matrix['runs'])!=12:
        raise ValueError('Do not generate a twelve-run conclusion from an incomplete matrix')
    candidates = []
    for p in (ROOT/'results/consistency-suite').glob('*_r[123].json'):
        d = json.loads(p.read_text())
        if d.get('kind')=='consistency_suite_v1':
            candidates.append((p,d))
    _, expected, _ = references(ROOT/'data/territory_1m_v1')
    runs = []
    for item in matrix['runs']:
        matches = [(p,d) for p,d in candidates if d['prefix']==item['prefix']]
        if len(matches)!=1 or matches[0][1]['status']!='completed':
            raise AssertionError('Each included execution must have exactly one completed record')
        p,d = matches[0]
        if item['exit_code'] or not d['failed_batch_matches_retry_payload']:
            raise AssertionError('Unexpected execution or failed/retry payload definition')
        if {int(k):v for k,v in d['expected'].items()}!=expected:
            raise AssertionError('Run oracle differs from independently generated reference')
        for r in d['requests']:
            if r['status']!='ok':
                continue
            version = r['observed_version']
            actual = expected_rows(expected,version,r['territory']) if version is not None else r['actual']
            if result_digest(actual)!=r['result_sha256'] or len(actual)!=r['row_count']:
                raise AssertionError('Stored response payload/hash mismatch')
            if classify_result(actual,expected,r['territory'])!=version:
                raise AssertionError('Recorded result classification does not reproduce')
        rebuilt = summarize_suite(deepcopy(d['requests']),deepcopy(d['updates']))
        if rebuilt!=d['summary']:
            raise AssertionError('Raw requests do not reproduce the recorded summary')
        runs.append((p,d))
    critical = ['consistency_suite_workload.py','consistency_metrics.py','run_consistency_performance.py',
                'run_consistency_matrix.py','publication_workload.py','run_publication_performance.py',
                'territory_platforms.py','territory_data.py','run_feasibility.py','run_correctness.py',
                'probe_atomic_publication.py']
    for name in critical:
        if len({d['source_sha256'][name] for _,d in runs})!=1:
            raise AssertionError('Measured source changed: '+name)
    for key in ('protocol_sha256','oracle_sha256','lockfile_sha256'):
        if len({d[key] for _,d in runs})!=1:
            raise AssertionError('Protocol/input/runtime mismatch')
    for rep in (1,2,3):
        group = [d for _,d in runs if d['repetition']==rep]
        if {d['mode'] for d in group}!=set(MODES):
            raise AssertionError('Missing/duplicate configuration in repetition')
        if len({tuple(d['territory_permutation']) for d in group})!=1:
            raise AssertionError('Matched request parameters differ')
    return runs, expected, critical


def analyze(matrix_path):
    runs, expected, critical = audited_runs(matrix_path)
    output = {'kind':'consistency_suite_analysis', 'generated_at_utc':datetime.now(timezone.utc).isoformat(),
              'matrix':str(matrix_path.relative_to(ROOT)), 'matrix_sha256':digest(matrix_path),
              'critical_source_hashes_verified_equal':critical, 'modes':{}, 'per_run':[],
              'evidence':[{'path':str(p.relative_to(ROOT)),'sha256':digest(p)} for p,_ in runs]}
    output['server_version_observations'] = {
        platform:sorted({json.dumps(d['configuration']['version']) for _,d in runs if d['platform']==platform})
        for platform in ('snowflake','clickhouse')}
    output['server_versions_stable_within_platform'] = all(len(v)==1 for v in output['server_version_observations'].values())
    for mode in DISPLAY:
        group = sorted([d for _,d in runs if d['mode']==mode],key=lambda d:d['repetition'])
        requests = [r for d in group for r in d['requests']]
        updates = [u for d in group for u in d['updates']]
        bounds = [u.get('two_consecutive_current_observed_within_seconds') for u in updates if not u['fail']]
        available = [n for n in bounds if n is not None]
        bad = [(d,r) for d in group for r in d['requests'] if r['status']=='ok' and not r['correct']]
        signatures = Counter()
        mixed_numeric_reports = 0
        for _,r in bad:
            if 'actual' in r:
                signatures[json.dumps(business_states(r['actual'],expected,r['territory']),sort_keys=True)] += 1
                projected = [row[:-1] for row in r['actual']]
                mixed_numeric_reports += not any(
                    projected == [row[:-1] for row in expected_rows(expected,v,r['territory'])]
                    for v in (1,2))
        output['modes'][mode] = {
            'label':LABELS[mode], 'overall':subset_metrics(requests),
            'phases':{name:subset_metrics([r for r in requests if lo<=r['scheduled_seconds']<hi])
                      for name,lo,hi in PHASES},
            'families':{name:subset_metrics([r for r in requests if r['family']==name])
                        for name in ('all_territories','one_territory')},
            'before_injected_failure':subset_metrics([r for r in requests if r['scheduled_seconds']<180]),
            'after_injected_failure':subset_metrics([r for r in requests if r['scheduled_seconds']>=180]),
            'per_run_p50_seconds':[d['summary']['p50_seconds'] for d in group],
            'per_run_p95_seconds':[d['summary']['p95_seconds'] for d in group],
            'per_run_error_fraction':[d['summary']['overall_error_rates']['incorrect_fraction_of_returned'] for d in group],
            'publication_confirmation_bounds_seconds':bounds,
            'publication_confirmation_median_seconds':statistics.median(available) if available else None,
            'successful_changes_confirmed_within_30s':sum(u.get('freshness_target_passed',False) for u in updates if not u['fail']),
            'contract_passes':sum(d['summary']['contract_passed'] for d in group),
            'final_state_matches':sum(d['final_validation']['matches_expected_version_6'] for d in group),
            'bad_report_business_state_signatures':dict(signatures),
            'supplementary_numeric_audit':{
                'introduced':'Post-run evidence review; supplements, never replaces, frozen primary metric',
                'business_columns_match_neither_complete_state':mixed_numeric_reports,
                'business_columns_match_a_complete_state_but_version_contract_fails':len(bad)-mixed_numeric_reports},
            'client_cpu_seconds':[d['client_process_cpu_seconds'] for d in group],
            'max_scheduler_lag_seconds':max(d['summary']['max_scheduler_lag_seconds'] for d in group),
            'first_bad_examples':[{'repetition':d['repetition'],'sequence':r['sequence'],
                                  'family':r['family'],'scheduled_seconds':r['scheduled_seconds'],
                                  'payload_quota_versions':r.get('payload_quota_versions'),
                                  'actual':r.get('actual'),'query_ids':r['query_ids']} for d,r in bad[:2]],
        }
    for p,d in runs:
        bad = [r for r in d['requests'] if r['status']=='ok' and not r['correct']]
        output['per_run'].append({'mode':d['mode'],'repetition':d['repetition'],
            'evidence':str(p.relative_to(ROOT)), 'summary':d['summary'], 'updates':d['updates'],
            'final_validation':{k:v for k,v in d['final_validation'].items() if k!='actual'},
            'first_bad_scheduled_seconds':min((r['scheduled_seconds'] for r in bad),default=None),
            'last_bad_scheduled_seconds':max((r['scheduled_seconds'] for r in bad),default=None),
            'timed_started_at_utc':d['timed_started_at_utc'], 'timed_completed_at_utc':d['timed_completed_at_utc']})
    direct,published,sf = [output['modes'][name] for name in ('ch_direct','ch_publication','sf_transaction')]
    output['comparisons'] = {
        'ch_pooled_median_increase_fraction':published['overall']['p50_seconds']/direct['overall']['p50_seconds']-1,
        'ch_publication_to_direct_paired_median_ratios':[b/a for a,b in zip(direct['per_run_p50_seconds'],published['per_run_p50_seconds'])],
        'sf_lower_median_than_ch_publication_pairs':sum(a<b for a,b in zip(sf['per_run_p50_seconds'],published['per_run_p50_seconds'])),
        'sf_pooled_median_reduction_vs_ch_publication':1-sf['overall']['p50_seconds']/published['overall']['p50_seconds'],
    }
    path = ROOT/'results/consistency-suite/analysis-v1.json'
    path.write_text(json.dumps(output,indent=2)+'\n')
    write_report(output)
    print(json.dumps({'analysis':str(path.relative_to(ROOT)),
        'modes':{mode:d['overall'] for mode,d in output['modes'].items()},
        'comparisons':output['comparisons']},indent=2))


def format_server_versions(observations):
    parts = []
    for platform, label in [('snowflake', 'Snowflake'), ('clickhouse', 'ClickHouse')]:
        entries = []
        for raw in observations.get(platform, []):
            parsed = json.loads(raw)
            row = parsed[0] if parsed and isinstance(parsed[0], list) else parsed
            entries.append(f'{row[0]} ({row[1]})' if len(row) > 1 else str(row[0]))
        if entries:
            parts.append(f"{label} {', '.join(entries)}")
    return '; '.join(parts)


def write_report(output):
    def ms(n): return f'{n*1000:.1f}' if n is not None else 'unavailable'
    def pc(n): return f'{n*100:.2f}%' if n is not None else 'unavailable'
    lines = ['# Matched error-rate and coordination benchmark', '',
        'This suite tests whether independently updating customer ownership and territory quotas '
        'exposes an incomplete business state, and measures report performance with publication '
        'coordination enabled. All twelve declared runs are included. The workload follows an '
        'earlier ClickHouse-favorable single-dimension pilot; this requirement was selected later '
        'and declared before its own execution. Earlier results remain separate. Error rates are conditional '
        'on this synthetic workload and deliberately injected failure schedule; they are not '
        'production error probabilities or database corruption rates.', '',
        '## What was held constant', '',
        'One million immutable sales, 100,000 customers and 100 territories; three 300-second '
        'runs per configuration; two arrivals/second; four readers and one writer. Half the '
        'reports cover all territories and half one shuffled territory. Each run has four '
        'successful two-table changes and one invalid-column failure after the customer write, '
        'followed by an identical-payload retry ten seconds later. No artificial pause separates '
        'writes. Critical measured-source, oracle, protocol and runtime-lock hashes were verified; matched parameter '
        'sequences and response payload hashes were checked independently.', '',
        'Existing Enterprise standard Gen2 XS Snowflake and two fixed 16 GiB / 4 vCPU ClickHouse '
        'replicas in AWS us-east-1, accessed from a Mac in Washington. Warm data, disabled result '
        'caches, synchronous ClickHouse inserts and sequential-consistency reads in both CH modes. '
        'These are equal business operations and workload conditions, not identical SQL or hardware. '
        'The local client also performed light orchestration and file analysis; it was not an '
        'isolated paid load generator. Per-run client CPU and scheduling delay are recorded.', '',
        f"Server versions stable within each platform across repetitions: **{output['server_versions_stable_within_platform']}** "
        f"({format_server_versions(output['server_version_observations'])}).", '',
        '## Configurations and overall observations', '',
        '| Configuration | Incorrect / returned | Incorrect rate | Query errors / drops | Correct, fresh, under 2 s / offered | Median ms | p95 ms |',
        '|---|---:|---:|---:|---:|---:|---:|']
    for mode in DISPLAY:
        d=output['modes'][mode]['overall']
        lines.append(f"| {LABELS[mode]} | {d['incorrect']}/{d['returned']} | {pc(d['incorrect_fraction_of_returned'])} | {d['query_errors']}/{d['dropped']} | {d['qualifying']}/{d['offered']} | {ms(d['p50_seconds'])} | {ms(d['p95_seconds'])} |")
    lines += ['', 'An incorrect report has at least one result that differs from every permitted complete '
        'state. The old complete state is allowed during a change and before its freshness deadline. '
        'The analysis JSON also reports incorrect/offered; query exceptions and dropped slots are '
        'never removed from the offered-work denominator. A missing/stale result does not become '
        'correct just because its response was fast.', '',
        'Snowflake transaction uses BEGIN, the two DML statements, then COMMIT; on the injected '
        'failure the caller explicitly issues ROLLBACK. The independent Snowflake control uses '
        'the same writes and report SELECT without that grouping. ClickHouse direct resolves '
        'latest values from the same append-only layout used by the publication mode. The latter '
        'adds a committed-version ledger, reads that manifest, and filters both dimensions to '
        'the pinned version set. Thus the extra ClickHouse read is timed, while the direct mode '
        'has no publication marker/filter. All modes can execute their normal single-table writes.', '',
        '## Separate ordinary updates from the injected failure', '',
        '| Configuration | Baseline [0,60) | Normal updates [60,180) | Failed attempt [180,190) | Retry/after [190,240) | Later update [240,300) |',
        '|---|---:|---:|---:|---:|---:|']
    for mode in DISPLAY:
        cells=[]
        for phase,_,_ in PHASES:
            d=output['modes'][mode]['phases'][phase]
            cells.append(f"{d['incorrect']}/{d['returned']} ({pc(d['incorrect_fraction_of_returned'])})")
        lines.append('| '+LABELS[mode]+' | '+' | '.join(cells)+' |')
    lines += ['', 'Cells show incorrect/returned and the corresponding percentage. Phase boundaries '
        'use scheduled arrival time, so requests near an update boundary can span it. There was '
        'one deliberately failed attempt among five attempts per run; the overall percentage '
        'depends on this chosen schedule and the 50/50 report mix. Short inconsistent windows '
        'can fall between observations at this load. Reports during one failure episode are '
        'correlated; they are not independent Bernoulli trials for a population confidence '
        'interval. Zero observed errors does not prove that every possible interleaving is safe.', '',
        'The failed batch and retry have identical business payloads. The earlier suite used '
        'a failed-only sentinel to exercise leakage after a different subsequent batch; its '
        'results are preserved separately and are not pooled into this error rate.', '',
        '![Consistency error rates across configurations and phases](figures/consistency-errors-v1.svg)', '',
        '| Configuration | All-territory incorrect / returned | Single-territory incorrect / returned |',
        '|---|---:|---:|']
    for mode in DISPLAY:
        a,b=[output['modes'][mode]['families'][name] for name in ('all_territories','one_territory')]
        lines.append(f"| {LABELS[mode]} | {a['incorrect']}/{a['returned']} | {b['incorrect']}/{b['returned']} |")
    lines += ['', '### Supplementary numeric audit', '',
        'The frozen primary metric includes the instrumented publication version. A supplementary '
        'audit added during evidence review also removes that column and compares the remaining '
        'business values with both complete intended states. A single-territory projection can '
        'coincidentally match a complete state when its quota is unchanged, while still violating '
        'the declared version contract. These categories do not change the primary numerator.', '',
        '| Configuration | Mixed business values, even ignoring version | Business values match a complete state but version contract fails |',
        '|---|---:|---:|']
    for mode in DISPLAY:
        numeric=output['modes'][mode]['supplementary_numeric_audit']
        lines.append(f"| {LABELS[mode]} | {numeric['business_columns_match_neither_complete_state']} | {numeric['business_columns_match_a_complete_state_but_version_contract_fails']} |")
    lines += ['', '## Every repetition', '',
        '| Configuration / repetition | Incorrect / returned | Median ms | p95 ms | Contract | Final state repaired/correct |',
        '|---|---:|---:|---:|---|---|']
    for run in output['per_run']:
        d=run['summary'];r=d['overall_error_rates']
        lines.append(f"| {LABELS[run['mode']]} {run['repetition']} | {r['incorrect']}/{r['returned']} | {ms(d['p50_seconds'])} | {ms(d['p95_seconds'])} | {'Pass' if d['contract_passed'] else 'Fail'} | {run['final_validation']['matches_expected_version_6']} |")
    lines += ['', 'Correctness-contract failures are retained results, not failed executions to discard. '
        'An identical-payload retry may repair the business state after an incorrect report was '
        'already returned. The final state does not erase those earlier observations.', '',
        '| Configuration | Complete changes confirmed within 30 s | Median confirmation bound | Final state correct |',
        '|---|---:|---:|---:|']
    for mode in DISPLAY:
        d=output['modes'][mode]
        bound=d['publication_confirmation_median_seconds']
        bound_text=f'{bound:.3f} s' if bound is not None else 'unavailable'
        lines.append(f"| {LABELS[mode]} | {d['successful_changes_confirmed_within_30s']}/12 | {bound_text} | {d['final_state_matches']}/3 |")
    lines += ['', 'Confirmation requires two consecutive current all-territory reports, sampled once '
        'per second. It is an observation bound, not exact commit latency. Checking successful '
        'changes prevents a configuration from appearing correct merely by serving old data forever.', '',
        '## What adding ClickHouse publication coordination changed', '',
        '| Repetition | Direct median ms | Publication median ms | Change in median |',
        '|---|---:|---:|---:|']
    direct,published=[output['modes'][name] for name in ('ch_direct','ch_publication')]
    for i,(a,b) in enumerate(zip(direct['per_run_p50_seconds'],published['per_run_p50_seconds']),1):
        lines.append(f'| {i} | {ms(a)} | {ms(b)} | {pc(b/a-1)} |')
    lines += ['', f"Pooled median increase: **{pc(output['comparisons']['ch_pooled_median_increase_fraction'])}**. "
        'This compares contemporary runs of the same ClickHouse layout, workload and report '
        'contract while changing the publication mechanism. It includes the manifest request, '
        'version filtering and publication writes as a bundle. The WAN path, connector and '
        'changing background conditions are part of the measurement; this is not a universal '
        'coordination tax or isolated server-engine cost. No significance or p99 claim is made.', '',
        f"Snowflake transaction had the lower median than ClickHouse publication in **{output['comparisons']['sf_lower_median_than_ch_publication_pairs']}/3** "
        f"repetitions; the pooled reduction was **{pc(output['comparisons']['sf_pooled_median_reduction_vs_ch_publication'])}**. "
        'The overall table retains p95 as well. Speed claims apply to these complete application '
        'paths and configurations, with their correctness results beside them.', '',
        '![Response time with and without publication coordination](figures/consistency-latency-v1.svg)', '',
        '## Interpretation and limits', '',
        'The independent Snowflake control separates the effect of multi-table coordination '
        'from a claim of inherently wrong database calculations. The useful product distinction '
        'is whether this relational workflow can use a native transaction boundary or needs '
        'publication-aware application/report logic. A direct implementation that violates the '
        'business contract is not an acceptable faster substitute for a correct implementation.', '',
        'This does not establish that ClickHouse cannot produce consistent analytics or that '
        'this exact workaround is necessary. Atomic single-block insertion with a consolidated '
        'data model, different publication metadata handling and other tuning are untested '
        'alternatives. The tested injected error is not a process crash, partition, ambiguous '
        'acknowledgment or multi-writer conflict. Native Snowflake statements still need an '
        'explicit transaction and rollback where used here.', '',
        'The twelve runs follow a predeclared interleaved order, which is not a fully balanced '
        'randomized design. Analysis and reporting helpers were added during execution; the '
        'eleven critical measured modules, protocol, oracle and runtime lock stayed unchanged. '
        'The supplementary numeric-column audit was added during evidence review and leaves '
        'the frozen primary metric intact.', '',
        'No engineering-hours savings, outage costs, general failure probabilities or overall '
        'infrastructure-cost advantage are inferred. Existing trial services funded the runs. '
        'Resource monitor readings, telemetry overhead and retained-table/idle considerations '
        'are recorded in the cost ledger. The earlier provisional compute-rate model remains '
        'separate from actual account billing.', '',
        '## Evidence', '',
        '- [Frozen protocol](consistency-suite-protocol-v1.md).',
        '- [Analysis JSON with raw-file hashes](../results/consistency-suite/analysis-v1.json).',
        '- [Mode implementations](../scripts/consistency_suite_workload.py).',
        '- [Matched runner](../scripts/run_consistency_performance.py) and [matrix](../scripts/run_consistency_matrix.py).',
        '- [Original coordinated performance result](coherent-report-performance-results-v1.md), preserved separately.',
        '- [Cost ledger](cost-ledger.md).', '']
    for run in output['per_run']:
        lines.append(f"- [{LABELS[run['mode']]} repetition {run['repetition']}](../{run['evidence']}): {run['timed_started_at_utc']} to {run['timed_completed_at_utc']}.")
    (ROOT/'docs/consistency-suite-results-v1.md').write_text('\n'.join(lines)+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--matrix',type=Path,required=True)
    analyze(parser.parse_args().matrix.resolve())
