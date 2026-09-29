# Performance and cost of correct territory reporting

Proposal following Daron's acceptance of the atomic-publication customer scenario,
September 28 Pacific / September 29 UTC. This document defines the next measurement
direction. No additional cloud run was executed to prepare it; execution details must
be frozen before measurement. Existing capability and speed findings remain unchanged.

## Question

How quickly, and at what infrastructure cost, can each implementation keep territory
attainment reports responsive and correct while customer assignments and quotas change?

The hypothesized link to Snowflake's native transaction advantage is less application
coordination in publishing/reading complete states. Extra coordination can consume time,
compute and retained storage. Those costs must be measured; fewer custom mechanisms do
not automatically mean lower latency or a lower bill. ClickHouse's query speed can offset
its publication overhead. Do not convert statement counts or code length into cost estimates.

## Equal service requirements

Proposed diagnostic targets, not customer-provided SLAs:

- No observed report combining mismatched customer and quota states; no failed batch visible.
- At least 95% of offered report requests complete within two seconds of their scheduled
  arrival. Drops, timeouts and errors stay in the offered-request denominator.
- Each successful refresh is observed as a complete new state within 30 seconds of change
  submission. Old complete states may be served while a refresh is in progress, but cannot
  remain indefinitely. Retain polling resolution and any later stale-state regressions.
- During an intentionally failed refresh, retain the last complete published state.
  Measure a scheduled retry's publication separately; continuing to serve correct old
  data is not itself an outage or a corruption incident.

## Bounded first performance pass

Reuse the existing 1M sales / 100k customers / 100 territories and trial configurations.
Propose three five-minute repetitions per platform at two reports/second: 600 offered
reports per run, 1,800 per platform. Alternate platform run order and report each run's
outcome, rather than only a favorable pooled statistic. This is a starting workload, not
a saturation or production-scale capacity claim.

Use matched report parameters and repeated 10k-customer/100-quota business refreshes.
Include normal publication and one explicitly scheduled failed attempt plus retry per
run; report these phases separately. Exact schedules, parameter diversity, warmup,
client capacity, failure point and cleanup must be fixed before execution. The deliberately
high failure exposure is a stress case, not an estimate of customer failure frequency.

Snowflake uses native transactions; ClickHouse uses a reviewed coherent-publication
implementation. Include the complete read path, including any version lookup, in timing.
Permit reasonable vendor-specific optimization and document it. The existing two-call
ClickHouse reader is not established as the fastest possible design. A consolidated
single-table/block approach remains a credible alternative; conclusions must identify
the tested implementation rather than assert universal product rankings.

Remove the previous capability probe's artificial checkpoints between writes. Readers
arrive independently at a fixed rate while the writer changes data. Measure:

| Metric | Customer meaning |
|---|---|
| Complete-change visibility | Time from submitting a change until a report shows the complete new state |
| Report response time, including p95 and sample counts | How long users wait, including during updates and retries |
| Correct, timely response share | How many offered requests return an allowed complete state within the response target |
| Failure and retry behavior | Whether old state remains available, and when the successful retry becomes visible |
| Workload infrastructure cost | Cost of queries, updates, publication/retry work and required maintenance under the same offered work |

Keep individual request/refresh timings, expected-state checks, server query IDs, missed
slots and resource states. The Washington-to-us-east-1 runner remains a limitation; check
client saturation and preserve server timing as diagnostic evidence.

## Cost accounting

Use the same offered workload and service requirements. Compare cost efficiency only
with correctness, freshness and response-target outcomes visible alongside it.

`USD per 1,000 qualifying reports = workload infrastructure cost / qualifying report count × 1,000`

A qualifying report is correct, meets the declared freshness rule and arrives within the
response target. Report the total offered count and all exclusions. A configuration that
fails the service requirements is not an equivalent cheap solution, even if some requests
qualify. A configuration that never publishes new states fails the freshness requirement.

Compute costs include every replica/cluster and the billing window, not just query CPU
time. Include measured storage, applicable transfer, required maintenance and startup/idle
charges where they belong to the declared customer workload. Do not assume Snowflake's
native transactions eliminate storage or maintenance work.

Keep total experiment consumption (loading, validation, telemetry, switching between
vendors, and idle gaps) in the trial ledger. Do not charge an artificial alternating-run
gap to one vendor's modeled continuous-serving workload while excluding the other's
overhead. Separate observed account consumption from a clearly labeled workload cost model.
Neither is zero merely because trial credits cover the bill.

Verify account edition/tier, regional rates, billing units and delayed metering before
publishing USD figures. Snowflake warehouse charges have a startup minimum, and active
ClickHouse capacity can accrue cost between queries. Relevant primary sources:
[Snowflake compute billing](https://docs.snowflake.com/en/user-guide/cost-understanding-compute),
[Snowflake usage accounting](https://docs.snowflake.com/en/user-guide/cost-exploring-compute),
[ClickHouse pricing](https://clickhouse.com/pricing), and
[ClickHouse billing explanation](https://clickhouse.com/blog/how-cloud-data-warehouses-bill-you).

Short tests do not establish long-term history-storage or cleanup cost. If history growth
becomes a material claim, declare equal retention requirements and measure compaction and
cleanup on both designs in a separate bounded stage. Do not charge speculative engineer
salaries, outages or hypothetical business losses to the benchmark.

## Interpretation

A measured Snowflake lead in publication time, response performance under refreshes, or
cost while meeting the same service requirements would connect the demonstrated native
capability to a quantitative advantage. ClickHouse may still win those measurements.
Either outcome leaves the existing native-transaction finding intact. Start with this
bounded pass; broaden load/scale only when the results justify a specific next question.
