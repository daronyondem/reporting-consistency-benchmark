# Matched error-rate and coordination benchmark

This suite tests whether independently updating customer ownership and territory quotas exposes an incomplete business state, and measures report performance with publication coordination enabled. All twelve declared runs are included. The workload follows an earlier ClickHouse-favorable single-dimension pilot; this requirement was selected later and declared before its own execution. Earlier results remain separate. Error rates are conditional on this synthetic workload and deliberately injected failure schedule; they are not production error probabilities or database corruption rates.

## What was held constant

One million immutable sales, 100,000 customers and 100 territories; three 300-second runs per configuration; two arrivals/second; four readers and one writer. Half the reports cover all territories and half one shuffled territory. Each run has four successful two-table changes and one invalid-column failure after the customer write, followed by an identical-payload retry ten seconds later. No artificial pause separates writes. Critical measured-source, oracle, protocol and runtime-lock hashes were verified; matched parameter sequences and response payload hashes were checked independently.

Existing Enterprise standard Gen2 XS Snowflake and two fixed 16 GiB / 4 vCPU ClickHouse replicas in AWS us-east-1, accessed from a Mac in Washington. Warm data, disabled result caches, synchronous ClickHouse inserts and sequential-consistency reads in both CH modes. These are equal business operations and workload conditions, not identical SQL or hardware. The local client also performed light orchestration and file analysis; it was not an isolated paid load generator. Per-run client CPU and scheduling delay are recorded.

Server versions stable within each platform across repetitions: **True** (Snowflake 10.35.101 (AWS_US_EAST_1); ClickHouse 26.4.1.2359).

## Configurations and overall observations

| Configuration | Incorrect / returned | Incorrect rate | Query errors / drops | Correct, fresh, under 2 s / offered | Median ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|
| Snowflake transaction | 0/1800 | 0.00% | 0/0 | 1799/1800 | 272.4 | 464.4 |
| ClickHouse direct | 64/1800 | 3.56% | 0/0 | 1736/1800 | 180.9 | 201.2 |
| ClickHouse publication | 0/1800 | 0.00% | 0/0 | 1800/1800 | 292.0 | 320.0 |
| Snowflake independent control | 74/1800 | 4.11% | 0/0 | 1726/1800 | 272.2 | 426.7 |

An incorrect report has at least one result that differs from every permitted complete state. The old complete state is allowed during a change and before its freshness deadline. The analysis JSON also reports incorrect/offered; query exceptions and dropped slots are never removed from the offered-work denominator. A missing/stale result does not become correct just because its response was fast.

Snowflake transaction uses BEGIN, the two DML statements, then COMMIT; on the injected failure the caller explicitly issues ROLLBACK. The independent Snowflake control uses the same writes and report SELECT without that grouping. ClickHouse direct resolves latest values from the same append-only layout used by the publication mode. The latter adds a committed-version ledger, reads that manifest, and filters both dimensions to the pinned version set. Thus the extra ClickHouse read is timed, while the direct mode has no publication marker/filter. All modes can execute their normal single-table writes.

## Separate ordinary updates from the injected failure

| Configuration | Baseline [0,60) | Normal updates [60,180) | Failed attempt [180,190) | Retry/after [190,240) | Later update [240,300) |
|---|---:|---:|---:|---:|---:|
| Snowflake transaction | 0/360 (0.00%) | 0/720 (0.00%) | 0/60 (0.00%) | 0/300 (0.00%) | 0/360 (0.00%) |
| ClickHouse direct | 0/360 (0.00%) | 2/720 (0.28%) | 56/60 (93.33%) | 4/300 (1.33%) | 2/360 (0.56%) |
| ClickHouse publication | 0/360 (0.00%) | 0/720 (0.00%) | 0/60 (0.00%) | 0/300 (0.00%) | 0/360 (0.00%) |
| Snowflake independent control | 0/360 (0.00%) | 6/720 (0.83%) | 51/60 (85.00%) | 13/300 (4.33%) | 4/360 (1.11%) |

Cells show incorrect/returned and the corresponding percentage. Phase boundaries use scheduled arrival time, so requests near an update boundary can span it. There was one deliberately failed attempt among five attempts per run; the overall percentage depends on this chosen schedule and the 50/50 report mix. Short inconsistent windows can fall between observations at this load. Reports during one failure episode are correlated; they are not independent Bernoulli trials for a population confidence interval. Zero observed errors does not prove that every possible interleaving is safe.

The failed batch and retry have identical business payloads. The earlier suite used a failed-only sentinel to exercise leakage after a different subsequent batch; its results are preserved separately and are not pooled into this error rate.

![Consistency error rates across configurations and phases](figures/consistency-errors-v1.svg)

| Configuration | All-territory incorrect / returned | Single-territory incorrect / returned |
|---|---:|---:|
| Snowflake transaction | 0/900 | 0/900 |
| ClickHouse direct | 34/900 | 30/900 |
| ClickHouse publication | 0/900 | 0/900 |
| Snowflake independent control | 36/900 | 38/900 |

### Supplementary numeric audit

The frozen primary metric includes the instrumented publication version. A supplementary audit added during evidence review also removes that column and compares the remaining business values with both complete intended states. A single-territory projection can coincidentally match a complete state when its quota is unchanged, while still violating the declared version contract. These categories do not change the primary numerator.

| Configuration | Mixed business values, even ignoring version | Business values match a complete state but version contract fails |
|---|---:|---:|
| Snowflake transaction | 0 | 0 |
| ClickHouse direct | 57 | 7 |
| ClickHouse publication | 0 | 0 |
| Snowflake independent control | 65 | 9 |

## Every repetition

| Configuration / repetition | Incorrect / returned | Median ms | p95 ms | Contract | Final state repaired/correct |
|---|---:|---:|---:|---|---|
| Snowflake transaction 1 | 0/600 | 280.9 | 514.4 | Pass | True |
| ClickHouse direct 1 | 20/600 | 180.3 | 196.4 | Fail | True |
| Snowflake independent control 1 | 25/600 | 276.4 | 427.6 | Fail | True |
| ClickHouse publication 1 | 0/600 | 294.2 | 320.9 | Pass | True |
| ClickHouse publication 2 | 0/600 | 286.8 | 310.5 | Pass | True |
| Snowflake independent control 2 | 24/600 | 273.5 | 432.1 | Fail | True |
| ClickHouse direct 2 | 24/600 | 182.8 | 203.5 | Fail | True |
| Snowflake transaction 2 | 0/600 | 264.8 | 456.9 | Pass | True |
| ClickHouse direct 3 | 20/600 | 180.0 | 201.2 | Fail | True |
| Snowflake transaction 3 | 0/600 | 269.5 | 433.7 | Pass | True |
| ClickHouse publication 3 | 0/600 | 296.5 | 323.4 | Pass | True |
| Snowflake independent control 3 | 25/600 | 266.9 | 419.8 | Fail | True |

Correctness-contract failures are retained results, not failed executions to discard. An identical-payload retry may repair the business state after an incorrect report was already returned. The final state does not erase those earlier observations.

| Configuration | Complete changes confirmed within 30 s | Median confirmation bound | Final state correct |
|---|---:|---:|---:|
| Snowflake transaction | 12/12 | 4.454 s | 3/3 |
| ClickHouse direct | 12/12 | 2.177 s | 3/3 |
| ClickHouse publication | 12/12 | 2.789 s | 3/3 |
| Snowflake independent control | 12/12 | 3.884 s | 3/3 |

Confirmation requires two consecutive current all-territory reports, sampled once per second. It is an observation bound, not exact commit latency. Checking successful changes prevents a configuration from appearing correct merely by serving old data forever.

## What adding ClickHouse publication coordination changed

| Repetition | Direct median ms | Publication median ms | Change in median |
|---|---:|---:|---:|
| 1 | 180.3 | 294.2 | 63.19% |
| 2 | 182.8 | 286.8 | 56.92% |
| 3 | 180.0 | 296.5 | 64.73% |

Pooled median increase: **61.40%**. This compares contemporary runs of the same ClickHouse layout, workload and report contract while changing the publication mechanism. It includes the manifest request, version filtering and publication writes as a bundle. The WAN path, connector and changing background conditions are part of the measurement; this is not a universal coordination tax or isolated server-engine cost. No significance or p99 claim is made.

Snowflake transaction had the lower median than ClickHouse publication in **3/3** repetitions; the pooled reduction was **6.72%**. The overall table retains p95 as well. Speed claims apply to these complete application paths and configurations, with their correctness results beside them.

![Response time with and without publication coordination](figures/consistency-latency-v1.svg)

## Interpretation and limits

The independent Snowflake control separates the effect of multi-table coordination from a claim of inherently wrong database calculations. The useful product distinction is whether this relational workflow can use a native transaction boundary or needs publication-aware application/report logic. A direct implementation that violates the business contract is not an acceptable faster substitute for a correct implementation.

This does not establish that ClickHouse cannot produce consistent analytics or that this exact workaround is necessary. Atomic single-block insertion with a consolidated data model, different publication metadata handling and other tuning are untested alternatives. The tested injected error is not a process crash, partition, ambiguous acknowledgment or multi-writer conflict. Native Snowflake statements still need an explicit transaction and rollback where used here.

The twelve runs follow a predeclared interleaved order, which is not a fully balanced randomized design. Analysis and reporting helpers were added during execution; the eleven critical measured modules, protocol, oracle and runtime lock stayed unchanged. The supplementary numeric-column audit was added during evidence review and leaves the frozen primary metric intact.

No engineering-hours savings, outage costs, general failure probabilities or overall infrastructure-cost advantage are inferred. Existing trial services funded the runs. Resource monitor readings, telemetry overhead and retained-table/idle considerations are recorded in the cost ledger. The earlier provisional compute-rate model remains separate from actual account billing.

## Evidence

- [Frozen protocol](consistency-suite-protocol-v1.md).
- [Analysis JSON with raw-file hashes](../results/consistency-suite/analysis-v1.json).
- [Mode implementations](../scripts/consistency_suite_workload.py).
- [Matched runner](../scripts/run_consistency_performance.py) and [matrix](../scripts/run_consistency_matrix.py).
- [Original coordinated performance result](coherent-report-performance-results-v1.md), preserved separately.
- [Cost ledger](cost-ledger.md).

- [Snowflake transaction repetition 1](../results/consistency-suite/20260929T062909922953Z_sf_transaction_r1.json): 2026-09-29T06:29:31.204371+00:00 to 2026-09-29T06:34:31.213937+00:00.
- [ClickHouse direct repetition 1](../results/consistency-suite/20260929T063434948631Z_ch_direct_r1.json): 2026-09-29T06:34:55.447701+00:00 to 2026-09-29T06:39:55.455525+00:00.
- [Snowflake independent control repetition 1](../results/consistency-suite/20260929T063955999771Z_sf_independent_r1.json): 2026-09-29T06:40:13.055206+00:00 to 2026-09-29T06:45:13.058631+00:00.
- [ClickHouse publication repetition 1](../results/consistency-suite/20260929T064516753320Z_ch_publication_r1.json): 2026-09-29T06:45:23.832839+00:00 to 2026-09-29T06:50:23.842532+00:00.
- [ClickHouse publication repetition 2](../results/consistency-suite/20260929T065024459176Z_ch_publication_r2.json): 2026-09-29T06:50:31.417234+00:00 to 2026-09-29T06:55:31.420971+00:00.
- [Snowflake independent control repetition 2](../results/consistency-suite/20260929T065532045131Z_sf_independent_r2.json): 2026-09-29T06:55:49.939371+00:00 to 2026-09-29T07:00:49.942266+00:00.
- [ClickHouse direct repetition 2](../results/consistency-suite/20260929T070053362390Z_ch_direct_r2.json): 2026-09-29T07:00:58.879901+00:00 to 2026-09-29T07:05:58.885980+00:00.
- [Snowflake transaction repetition 2](../results/consistency-suite/20260929T070559392770Z_sf_transaction_r2.json): 2026-09-29T07:06:13.931748+00:00 to 2026-09-29T07:11:13.934226+00:00.
- [ClickHouse direct repetition 3](../results/consistency-suite/20260929T071117314253Z_ch_direct_r3.json): 2026-09-29T07:11:22.816473+00:00 to 2026-09-29T07:16:22.787450+00:00.
- [Snowflake transaction repetition 3](../results/consistency-suite/20260929T071623309780Z_sf_transaction_r3.json): 2026-09-29T07:16:39.601652+00:00 to 2026-09-29T07:21:39.608064+00:00.
- [ClickHouse publication repetition 3](../results/consistency-suite/20260929T072143063676Z_ch_publication_r3.json): 2026-09-29T07:21:50.162505+00:00 to 2026-09-29T07:26:50.169043+00:00.
- [Snowflake independent control repetition 3](../results/consistency-suite/20260929T072650785225Z_sf_independent_r3.json): 2026-09-29T07:27:07.685023+00:00 to 2026-09-29T07:32:07.692570+00:00.

## Post-run server reconciliation

| Configuration | Timed reports | SQL IDs matched | SQL calls/report | Injected failure matches |
|---|---:|---:|---:|---:|
| sf_transaction | 1800 | 1800/1800 | 1 | 3/3 |
| sf_independent | 1800 | 1800/1800 | 1 | 3/3 |
| ch_direct | 1800 | 1800/1800 | 1 | 3/3 |
| ch_publication | 1800 | 3600/3600 | 2 | 3/3 |

Vendor server-duration boundaries differ. Client response from scheduled arrival is the common comparison; client minus server time is not purely network latency. All unavailable billing fields and diagnostics remain in the raw evidence.

[Reconciled server and billing evidence](../results/consistency-suite/telemetry-analysis-v1.json).

- `sf_transaction` response `01c763d6-0303-4251-001f-1bef0002e3aa` took 2.077 s from scheduled arrival, including 3.2 ms scheduler delay. Its vendor server-duration sum was 1140 ms. This target miss remains included; the residual is not assigned to a specific cause.
