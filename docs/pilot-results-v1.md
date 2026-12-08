# Initial customer-reassignment pilot — preliminary evidence

The selected scenario is implemented and runnable. Both platforms passed the 1M-row
correctness stage. The subsequent short feasibility run completed successfully on both.
**ClickHouse had lower client-visible response times in this tested configuration.**
This pilot does not establish a Snowflake performance advantage or a general platform winner.

## What ran

- One million sales, 100,000 customers, 100 territories; fixed seeded data and exact integer cents.
- Correctness: 45 report comparisons per platform over original mappings, 1% changes, reset,
  10% changes, and reset. All matched the independent SQLite oracle on the first allowed round.
- Feasibility: one 60-second run per platform, 2 queries/second, 10% reassignment at 20 seconds.
- Snowflake standard Gen2 X-Small; ClickHouse fixed two replicas, each 16 GiB / 4 vCPU.
- Reused read connections; four readers and one updater; result cache disabled.
- One local Mac in Washington; both cloud accounts in AWS us-east-1.

## Observations

| Metric | Snowflake | ClickHouse |
|---|---:|---:|
| Scheduled / completed queries | 120 / 120 | 120 / 120 |
| Errors / dropped requests | 0 / 0 | 0 / 0 |
| Change submission to acknowledgment, seconds | 2.666 | 0.644 |
| Two consecutive current territory-total reports observed within, seconds | 5.752 | 2.629 |
| Maximum scheduler delay, milliseconds | 12.4 | 10.1 |

The current-report observation includes 1.5-second sampling and two confirmations. It is
**not exact commit/visibility latency**. Neither run showed a later observed primary-report
regression. Old answers during the update were retained; neither run produced an answer
outside the old/new reference states for the checked queries. All 120 responses per platform
arrived within the provisional two-second target measured from their scheduled slot.

### Client-visible median response times

Each row pools 40 observations across baseline and post-submission phases of a single run
(`response_seconds` excluding ~0–12 ms client scheduler delay; the later multi-run suites report
`response_from_schedule_seconds` inclusive of scheduler delay).
Phase-specific summaries and individual requests remain in the raw evidence.

| Report family | Snowflake, ms | ClickHouse, ms |
|---|---:|---:|
| territory_totals | 298.6 | 123.9 |
| portfolio | 255.8 | 111.9 |
| customer | 268.4 | 94.4 |

## Evidence and accounting

Server telemetry matches 120/120 Snowflake and 120/120 ClickHouse timed request IDs.
Vendor server-duration fields have different boundaries; they are diagnostic evidence,
while the client measurement is the common response-time definition. Do not attribute all
client/server differences to network latency without further instrumentation.

The Snowflake monitor displayed 0.05 credits used and 9.95 remaining in its
10.00-credit quota before a separate telemetry collection. That is not dollars, not the account
trial balance, and not complete/final metering. Both benchmark warehouses were verified
suspended after telemetry. The first no-warehouse telemetry attempt returned error 606;
a bounded standard-warehouse retry collected profiles and then suspended compute. Include
that extra activation/minimum billing in setup costs. Hourly metering returned no rows yet;
this does not mean zero consumption. ClickHouse idling remains 15 minutes and its idle tail
must be counted. USD attribution and refreshed account balances are still pending.

The first correctness insert log recorded a method representation instead of ClickHouse
insert query IDs. This logging bug was fixed before the timed run. Original evidence is
preserved; later server logs contain the insert history. Read-result correctness is unaffected.

## Limits and next stage

- One short, low-load trial and only 1M sales rows; the dimension fits comfortably in memory.
- Nine fixed report cases; a broader seeded parameter distribution is required for the final workload.
- Snowflake ran first; order, warmup, network, client-driver, and cache effects remain possible.
- Primary-report polling is too coarse to distinguish small visibility differences precisely.
- This normalized join baseline does not exhaust either vendor's tuning options.
- Counts and medians are descriptive; no stable p99 or production reliability claims.
- Current evidence supports feasibility and correctness, not a favorable Snowflake headline.

Next (recorded at pilot completion): retain the selected business scenario; assess a 10M-row feasibility size, inspect plans,
evaluate appropriate native tuning, and freeze repeated/interleaved runs and cost accounting
before final publication. Preserve results that favor ClickHouse or show both meeting the target.
*(Subsequent stages prioritized two-table consistency and failure coordination on the 1M-row dataset — see [atomic publication findings](atomic-publication-findings-v1.md) and [matched-suite results](consistency-suite-results-v1.md).)*

## Source files

- [20260929T010723631912Z_snowflake.json](../results/feasibility/20260929T010723631912Z_snowflake.json) — SHA-256 `6f98b70b5e1319f0ea9fabecc6b3cc3fc3f6391b0d0b78521f5621cd39dfa204`
- [20260929T010920252526Z_clickhouse.json](../results/feasibility/20260929T010920252526Z_clickhouse.json) — SHA-256 `d83fb8bf1163ba6e8b4f622ee0adfbfac31d23a9b1d9a5fb935858ebc0c55f02`
- [20260929T011336754575Z_snowflake_telemetry.json](../results/setup/20260929T011336754575Z_snowflake_telemetry.json) — SHA-256 `0aeba9480c1151e2f394e2f29d77ceb4c4553568e2ceebfe8b072e7d5339eb6c`
- [20260929T011225377290Z_clickhouse_telemetry.json](../results/setup/20260929T011225377290Z_clickhouse_telemetry.json) — SHA-256 `a08c96398b5e045884379e42b0d94586187d07a10fafe882318b5238dc8fe0e7`

Protocol: [feasibility v1](feasibility-protocol-v1.md).
Data and correctness contract: [scenario v1](scenario-spec-v1.md).
