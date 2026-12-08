# Coherent reporting: three-run performance results

Measured on September 29, 2026 UTC (September 28 Pacific). All six predeclared runs are included. The timed implementation, protocol, input oracle and locked runtime dependency hashes match across runs. Paired request parameter sequences also match. Analysis and telemetry utilities were added during execution but the code used by the timed workload did not change.

## Customer requirement and tested implementations

A territory reassignment changes customer ownership and sales quotas. Reports must show a coherent published state, exclude failed changes, and adopt each successful change within 30 s. At least 95% of offered requests must return correct, sufficiently fresh data within 2 s. These are declared experimental targets, not a production SLA supplied by a customer.

Snowflake: native transaction with explicit rollback. ClickHouse: append-only version histories, a publication ledger, a committed-version lookup before each report and sequential-consistency reads. The entire two-call ClickHouse report path is timed. This is a comparison of these designs; cached publication metadata, single-table/block publication and other designs were not evaluated.

Existing 1M immutable sales, 100k customers, 100 territories. Three 300 s runs/platform, 2 report arrivals/s, four readers and one writer. Equal mix of all-territory and single-territory reports. Four successful publications and one controlled invalid-column failure followed by a retry in every run. Data warm; result caches off; fresh isolated dimensions each run. Standard Gen2 XS Snowflake and fixed ClickHouse 2 × 16 GiB / 4 vCPU replicas; these are not asserted to have equivalent hardware.

## All measured runs

| Platform / repetition | Correct, fresh, on time / offered | Median ms | p95 ms | Incorrect / stale | Errors / drops | Contract |
|---|---:|---:|---:|---:|---:|---|
| snowflake 1 | 600/600 | 288.3 | 489.1 | 0/0 | 0/0 | Pass |
| clickhouse 1 | 600/600 | 304.2 | 329.8 | 0/0 | 0/0 | Pass |
| clickhouse 2 | 600/600 | 298.5 | 325.3 | 0/0 | 0/0 | Pass |
| snowflake 2 | 600/600 | 282.5 | 456.4 | 0/0 | 0/0 | Pass |
| snowflake 3 | 600/600 | 280.0 | 447.4 | 0/0 | 0/0 | Pass |
| clickhouse 3 | 600/600 | 297.2 | 339.4 | 0/0 | 0/0 | Pass |

Nearest-rank descriptive percentiles include scheduling delay and completed request transfer/parsing. Drops/errors are retained in the offered-work denominator. Three runs provide replication but do not establish production-tail estimates, p99, or a broad statistical guarantee.

## Pooled observations, with per-run results retained above

| Metric | Snowflake | ClickHouse |
|---|---:|---:|
| Correct, fresh and timely | 1800/1800 | 1800/1800 |
| Median response | 283.4ms | 299.6ms |
| p95 response | 471.8ms | 331.3ms |
| Successful refreshes confirmed within 30 s | 12/12 | 12/12 |
| Median two-report publication confirmation | 5.418s | 2.335s |
| Slowest observed publication confirmation | 6.297s | 3.302s |
| Failed attempts excluded | 3/3 | 3/3 |

Snowflake had the lower median in 3/3 paired repetitions and the lower p95 in 0/3. Report typical responses, slower responses and publication times separately; do not declare an overall performance winner from one selected metric. The client is a Mac in Washington reaching AWS us-east-1. Round trips and connector behavior are part of this measured application path, not proof of relative database-engine speed.

Publication figures are observational upper bounds from 1 Hz primary reports and two consecutive confirmations. They are not exact commit or visibility latencies. Failed-attempt-to-retry confirmation also includes the deliberately scheduled 10 s retry interval; correct old reports remained allowed during that period, so it is not an outage-duration metric.

![Coherent territory and quota reports across all three repetitions](figures/coherent-report-performance-v1.svg)

## Query shape and phase detail

| Shape | Snowflake median / p95 ms | ClickHouse median / p95 ms |
|---|---:|---:|
| all_territories | 284.7 / 477.9 | 310.6 / 335.2 |
| one_territory | 282.3 / 461.0 | 288.4 / 319.7 |

| Phase, both shapes | Snowflake median / p95 ms | ClickHouse median / p95 ms |
|---|---:|---:|
| baseline | 284.3 / 525.0 | 305.5 / 335.2 |
| normal_changes | 283.7 / 472.2 | 303.3 / 330.5 |
| failure_retry | 285.4 / 467.5 | 302.5 / 334.2 |
| later | 281.7 / 426.6 | 290.6 / 321.1 |

## Cost: a limited compute model, not an all-in bill

The current Snowflake consumption table prices AWS Gen2 XS at 1.35 credits/h and Enterprise us-east-1 at $3/credit: **$4.05/h**. ClickHouse publicly lists Enterprise default-profile compute at $0.39030 per 8 GiB unit-hour; the configured 32 GiB across both replicas is 4 units: **$1.5612/h**. The ClickHouse account plan/rate is not verified here, so its figure is explicitly an Enterprise price scenario, not the trial account invoice.

| Warm serving compute model | Snowflake Enterprise Gen2 XS | ClickHouse Enterprise rate scenario |
|---|---:|---:|
| 900 s declared report-serving windows | $1.0125 | $0.3903 |
| Per 1,000 qualifying reports | $0.5625 | $0.2168 |

This allocates continuous already-running capacity to the declared windows; it does not round each 300-second sample into a separately resumed service. Queries, writes and publication work within the window share that compute allocation. Loading, warmup, final validation, telemetry, alternating-vendor idle gaps and retained experiment tables belong to total experiment consumption and are additional. Cloud-services adjustments, actual average storage/backups, transfer and applicable account rates are not fully reconciled. Do not label this table total workload cost or TCO. Trial credits cover consumption but do not make economic cost zero.

Current ClickHouse calculator source still contains Basic/Scale compute entries with descriptions ending 2026-08-11. They were preserved as research evidence but not used as verified current rates. The Enterprise entry is also corroborated by the vendor pricing.md endpoint.

Sources: [Snowflake consumption table, effective 2026-09-25](https://www.snowflake.com/legal/creditconsumptiontable/), [ClickHouse pricing](https://clickhouse.com/pricing), [ClickHouse machine-readable pricing](https://clickhouse.com/pricing.md), [saved rate evidence](../results/publication-performance/public-list-price-research-20260929.json).

## Interpretation and limits

The earlier Snowflake advantage remains native atomic multi-table publication and explicit rollback with ordinary report joins. This stage adds measured application response, publication and retry behavior for two coherent implementations. It does not turn absence of observed errors into a production reliability guarantee. No crashes, partitions, ambiguous commits or multiple writers were tested.

No sizing search, saturation test, long-term compaction/retention study, same-region load generator or exhaustive vendor tuning was performed. Smaller/larger services or alternative publication designs can change the tradeoffs. The deliberate failure schedule is not an estimated customer failure rate. The native feature difference does not itself establish lower engineering cost, and no engineer-hour or outage-dollar savings were fabricated.

## Evidence and reproduction

- [Frozen protocol](correct-report-performance-protocol-v1.md).
- [Analysis JSON](../results/publication-performance/analysis-v1.json) includes every run, source hashes and recalculated metrics.
- [Analysis code](../scripts/analyze_publication_performance.py).
- [Matrix runner](../scripts/run_publication_matrix.py); each execution creates fresh isolated prefixes and consumes trial credits.
- Post-matrix telemetry reconciliation appears below. Billing snapshots and cleanup are detailed in the [cost ledger](cost-ledger.md).

- [snowflake repetition 1](../results/publication-performance/20260929T021444082744Z_snowflake_r1.json) — 2026-09-29T02:15:01.754247+00:00 to 2026-09-29T02:20:01.759496+00:00.
- [clickhouse repetition 1](../results/publication-performance/20260929T022005740549Z_clickhouse_r1.json) — 2026-09-29T02:20:28.066929+00:00 to 2026-09-29T02:25:28.078819+00:00.
- [clickhouse repetition 2](../results/publication-performance/20260929T022528693910Z_clickhouse_r2.json) — 2026-09-29T02:25:35.404944+00:00 to 2026-09-29T02:30:35.408216+00:00.
- [snowflake repetition 2](../results/publication-performance/20260929T023036088924Z_snowflake_r2.json) — 2026-09-29T02:30:53.321445+00:00 to 2026-09-29T02:35:53.285200+00:00.
- [snowflake repetition 3](../results/publication-performance/20260929T023557266129Z_snowflake_r3.json) — 2026-09-29T02:36:10.721137+00:00 to 2026-09-29T02:41:10.728086+00:00.
- [clickhouse repetition 3](../results/publication-performance/20260929T024114580727Z_clickhouse_r3.json) — 2026-09-29T02:41:21.635716+00:00 to 2026-09-29T02:46:21.643122+00:00.

## Post-run server verification

| Platform | Timed reports | Client SQL statements matched | Statements per report |
|---|---:|---:|---:|
| snowflake | 1800 | 1800/1800 | 1 |
| clickhouse | 1800 | 3600/3600 | 2 |

The complete two-statement ClickHouse report path includes reading the committed version set and executing the aggregation. Snowflake executes one joined report statement. These counts describe the tested implementations, not a minimum for every possible implementation.

Server timings are diagnostic because vendor boundaries differ; no client-minus-server value is labeled network latency. Missing billing rows or denied currency views are retained and do not imply zero charges. The compute model above remains separate from actual account billing.

[Telemetry reconciliation and billing evidence](../results/publication-performance/telemetry-analysis-v1.json).

| Diagnostic | Snowflake | ClickHouse |
|---|---:|---:|
| Median sum of server statement durations per report | 156.0 ms | 117.0 ms |

The lower ClickHouse server-duration sum and lower Snowflake client median can coexist: the tested report paths use different numbers of requests, drivers and query plans. This is not a causal isolation of network or coordination overhead.

The telemetry analysis also retains active dimension rows and bytes for each run. These are metadata snapshots from different storage engines, not average billed storage, a long-term growth rate or an infrastructure-cost advantage. ClickHouse histories include unpublished customer versions. History retention/compaction was not tested.

| Platform / repetition | Active dimension bytes |
|---|---:|
| snowflake 1 | 314,880 |
| snowflake 2 | 314,880 |
| snowflake 3 | 314,880 |
| clickhouse 1 | 593,772 |
| clickhouse 2 | 593,772 |
| clickhouse 3 | 593,772 |
