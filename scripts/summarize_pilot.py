"""Generate a preliminary pilot report from explicitly selected saved evidence."""

import argparse
import json
from pathlib import Path
import statistics

from territory_data import digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('snowflake', 'clickhouse', 'snowflake-telemetry', 'clickhouse-telemetry', 'output'):
        parser.add_argument('--' + name, required=True, type=Path)
    args = parser.parse_args()
    records = {p: json.loads(getattr(args, p).read_text()) for p in ('snowflake', 'clickhouse')}
    if any(r['status'] != 'completed' for r in records.values()):
        raise ValueError('Cannot summarize incomplete feasibility runs as successful')
    if records['snowflake']['protocol'] != records['clickhouse']['protocol']:
        raise ValueError('Protocol mismatch')
    if records['snowflake']['dataset_manifest_sha256'] != records['clickhouse']['dataset_manifest_sha256']:
        raise ValueError('Dataset mismatch')
    # This report's prose is specific to the successful first pilot, not an arbitrary run.
    for r in records.values():
        if len(r['requests']) != 120 or any(q['status'] != 'ok' or
                q['classification'] == 'other' or q['response_from_schedule_seconds'] > 2
                for q in r['requests']):
            raise ValueError('This run needs different report wording; refuse unsupported success claims')
    telemetry = {p: json.loads(getattr(args, p + '_telemetry').read_text()) for p in records}
    profiles = {}
    for platform, t in telemetry.items():
        profiles[platform] = {}
        for q in t['queries']:
            columns = [str(c).lower() for c in q.get('columns', [])]
            if 'query_id' in columns:
                for row in q.get('rows', []):
                    entry = dict(zip(columns, row))
                    if entry['query_id'] in profiles[platform]:
                        raise ValueError('Ambiguous duplicate server query IDs')
                    profiles[platform][entry['query_id']] = entry
    for family in ('territory_totals', 'portfolio', 'customer'):
        medians = [statistics.median(q['response_seconds'] for q in records[p]['requests']
                                    if q['family'] == family) for p in records]
        if medians[1] >= medians[0]:
            raise ValueError('This report headline does not describe the supplied results')
    monitor = next(q['rows'][0] for q in telemetry['snowflake']['queries']
                   if q['sql'].startswith('SHOW RESOURCE MONITORS'))
    states = telemetry['snowflake'].get('cleanup_warehouses', [])
    if len(states) != 2 or any(row[1] != 'SUSPENDED' for row in states):
        raise ValueError('Suspended-state evidence is missing')
    lines = ['# Initial customer-reassignment pilot — preliminary evidence', '',
             'The selected scenario is implemented and runnable. Both platforms passed the 1M-row',
             'correctness stage. The subsequent short feasibility run completed successfully on both.',
             '**ClickHouse had lower client-visible response times in this tested configuration.**',
             'This pilot does not establish a Snowflake performance advantage or a general platform winner.', '',
             '## What ran', '',
             '- One million sales, 100,000 customers, 100 territories; fixed seeded data and exact integer cents.',
             '- Correctness: 45 report comparisons per platform over original mappings, 1% changes, reset,',
             '  10% changes, and reset. All matched the independent SQLite oracle on the first allowed round.',
             '- Feasibility: one 60-second run per platform, 2 queries/second, 10% reassignment at 20 seconds.',
             '- Snowflake standard Gen2 X-Small; ClickHouse fixed two replicas, each 16 GiB / 4 vCPU.',
             '- Reused read connections; four readers and one updater; result cache disabled.',
             '- One local Mac in Washington; both cloud accounts in AWS us-east-1.', '',
             '## Observations', '',
             '| Metric | Snowflake | ClickHouse |', '|---|---:|---:|']
    sf, ch = records['snowflake'], records['clickhouse']
    lines.append(f"| Scheduled / completed queries | {sf['summary']['offered']} / {sf['summary']['completed']} | {ch['summary']['offered']} / {ch['summary']['completed']} |")
    lines.append(f"| Errors / dropped requests | {sf['summary']['errors']} / {sf['summary']['dropped']} | {ch['summary']['errors']} / {ch['summary']['dropped']} |")
    def metric(fn, decimals=3):
        return ' | '.join(f'{fn(r):.{decimals}f}' for r in (sf, ch))
    lines.append('| Change submission to acknowledgment, seconds | ' + metric(lambda r: r['update']['completed_seconds'] - r['update']['submitted_seconds']) + ' |')
    lines.append('| Two consecutive current territory-total reports observed within, seconds | ' + metric(lambda r: r['summary']['two_consecutive_current_total_reports_observed_within_seconds']) + ' |')
    lines.append('| Maximum scheduler delay, milliseconds | ' + metric(lambda r: r['summary']['max_schedule_delay_seconds'] * 1000, 1) + ' |')
    lines.extend(['', 'The current-report observation includes 1.5-second sampling and two confirmations. It is',
                  '**not exact commit/visibility latency**. Neither run showed a later observed primary-report',
                  'regression. Old answers during the update were retained; neither run produced an answer',
                  'outside the old/new reference states for the checked queries. All 120 responses per platform',
                  'arrived within the provisional two-second target measured from their scheduled slot.', '',
                  '### Client-visible median response times', '',
                  'Each row pools 40 observations across baseline and post-submission phases of a single run',
                  '(`response_seconds` excluding ~0–12 ms client scheduler delay; the later multi-run suites report',
                  '`response_from_schedule_seconds` inclusive of scheduler delay).',
                  'Phase-specific summaries and individual requests remain in the raw evidence.', '',
                  '| Report family | Snowflake, ms | ClickHouse, ms |', '|---|---:|---:|'])
    for family in ('territory_totals', 'portfolio', 'customer'):
        values = [statistics.median(q['response_seconds'] for q in records[p]['requests']
                                    if q['family'] == family and q['status'] == 'ok') * 1000 for p in records]
        lines.append(f'| {family} | {values[0]:.1f} | {values[1]:.1f} |')
    coverage = {p: sum(q.get('query_id') in profiles[p] for q in r['requests']) for p, r in records.items()}
    lines.extend(['', '## Evidence and accounting', '',
                  f"Server telemetry matches {coverage['snowflake']}/120 Snowflake and {coverage['clickhouse']}/120 ClickHouse timed request IDs.",
                  'Vendor server-duration fields have different boundaries; they are diagnostic evidence,',
                  'while the client measurement is the common response-time definition. Do not attribute all',
                  'client/server differences to network latency without further instrumentation.', '',
                  f'The Snowflake monitor displayed {monitor[2]} credits used and {monitor[3]} remaining in its',
                  f'{monitor[1]}-credit quota before a separate telemetry collection. That is not dollars, not the account',
                  'trial balance, and not complete/final metering. Both benchmark warehouses were verified',
                  'suspended after telemetry. The first no-warehouse telemetry attempt returned error 606;',
                  'a bounded standard-warehouse retry collected profiles and then suspended compute. Include',
                  'that extra activation/minimum billing in setup costs. Hourly metering returned no rows yet;',
                  'this does not mean zero consumption. ClickHouse idling remains 15 minutes and its idle tail',
                  'must be counted. USD attribution and refreshed account balances are still pending.', '',
                  'The first correctness insert log recorded a method representation instead of ClickHouse',
                  'insert query IDs. This logging bug was fixed before the timed run. Original evidence is',
                  'preserved; later server logs contain the insert history. Read-result correctness is unaffected.', '',
                  '## Limits and next stage', '',
                  '- One short, low-load trial and only 1M sales rows; the dimension fits comfortably in memory.',
                  '- Nine fixed report cases; a broader seeded parameter distribution is required for the final workload.',
                  '- Snowflake ran first; order, warmup, network, client-driver, and cache effects remain possible.',
                  '- Primary-report polling is too coarse to distinguish small visibility differences precisely.',
                  '- This normalized join baseline does not exhaust either vendor\'s tuning options.',
                  '- Counts and medians are descriptive; no stable p99 or production reliability claims.',
                  '- Current evidence supports feasibility and correctness, not a favorable Snowflake headline.', '',
                  'Next (recorded at pilot completion): retain the selected business scenario; assess a 10M-row feasibility size, inspect plans,',
                  'evaluate appropriate native tuning, and freeze repeated/interleaved runs and cost accounting',
                  'before final publication. Preserve results that favor ClickHouse or show both meeting the target.',
                  '*(Subsequent stages prioritized two-table consistency and failure coordination on the 1M-row dataset — see [atomic publication findings](atomic-publication-findings-v1.md) and [matched-suite results](consistency-suite-results-v1.md).)*', '',
                  '## Source files', ''])
    for name in ('snowflake', 'clickhouse', 'snowflake_telemetry', 'clickhouse_telemetry'):
        path = getattr(args, name)
        lines.append(f'- [{path.name}](../{path.as_posix()}) — SHA-256 `{digest(path)}`')
    lines.extend(['', 'Protocol: [feasibility v1](feasibility-protocol-v1.md).',
                  'Data and correctness contract: [scenario v1](scenario-spec-v1.md).', ''])
    args.output.write_text('\n'.join(lines))
    print(args.output)


if __name__ == '__main__':
    main()
