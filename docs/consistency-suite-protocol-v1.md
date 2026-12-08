# Matched correctness and coordination suite: protocol v1

Declared before the new timed cloud runs, September 29, 2026 UTC. Extends the study with an
uncoordinated baseline comparison while retaining the earlier coordinated benchmark unchanged.
Editorial framing does not determine any result or exclusion rule.

## Four configurations and the meaning of equal

| Mode | Business writes | Publication mechanism | Report path |
|---|---|---|---|
| `sf_transaction` | Customer MERGE, then quota UPDATE | Native BEGIN/COMMIT; explicit ROLLBACK on failure | One ordinary joined SELECT |
| `sf_independent` | Identical MERGE and UPDATE, same order | Each statement autocommits; no cross-table rollback | The same joined SELECT |
| `ch_direct` | Customer insert, then quota insert | Independent synchronous writes; no publication table | One joined SELECT over latest values |
| `ch_publication` | Identical customer and quota inserts, same order | Append committed-version marker; readers pin exact committed versions | Manifest SELECT plus joined SELECT |

Equal means the same logical dataset, changes, report contract, parameter sequence, arrival
pattern, failure point, retry payload and hardware settings. SQL/upsert mechanisms differ
by engine. It does not mean identical SQL or equivalent hardware. Both ClickHouse modes
use the same append-only MergeTree/Cloud SharedMergeTree layout and argMax latest-value
resolution, synchronous inserts and sequential-consistency reads. The direct mode removes
the publication marker and committed-version filtering; it does not remove the latest-value
resolution needed by this update design. Both Snowflake modes explicitly set AUTOCOMMIT TRUE;
the transaction mode groups the two DML statements with BEGIN/COMMIT.

The Snowflake independent-write configuration is an explicit control. It prevents attributing
the consequences of independent multi-table writes to a product's arithmetic or inherent
data corruption. The comparisons identify behavior of these designs. Native atomic single-block
ClickHouse insertion and other data-model designs are acknowledged, not tested here.

## Shared workload

- Reuse the original read-only 1M sales and deterministic SQLite oracle; create fresh
  isolated 100k-customer and 100-quota tables per run. Same quota formulas and 10k-customer
  reassignment file. Original benchmark tables are never overwritten.
- Three 300-second repetitions per mode; 600 arrivals per run at 2 reports/second, four
  reused readers and one writer. Equal alternating all-territory and single-territory
  reports. Same shuffled territory sequence in every mode of a repetition, seed 20260928+r.
- All-territory reports every second also sample publication. No artificial delay, diagnostic
  query or pause between writes. Independent natural server/network timings are included.
- Warm both query shapes before timing; result caches off. Same Washington Mac to AWS
  us-east-1. Existing standard Gen2 XS Snowflake and fixed two 16 GiB/4 vCPU ClickHouse replicas.
- Nominal schedule: 60 s publish changed state v2; 120 s restore original state v3;
  180 s attempt changed state v4 with invalid-column failure after customer write;
  190 s retry changed state with fresh version v5; 240 s restore original state v6.
- **The failed v4 and successful v5 retry use identical customer keys and target values.**
  No failed-only sentinel is introduced in this error-rate suite. This differs from the
  older adversarial capability/performance probe, which tested failed-only leakage even
  after a later, different successful batch. That earlier probe remains separate evidence.
  This choice lets a straightforward full-batch retry repair independent writes naturally.
- Expected invalid-column errors: Snowflake 904, ClickHouse 16. Unexpected writer/setup/
  cleanup failures stop the matrix; expected business-result mismatches do not. No caller
  retries or changes the predeclared traffic in response to observed error rates.

## Definitions and denominators

Every report is compared exactly against one complete intended business state and publication
version. The complete prior state is permitted while a new change is in progress and before
its 30-second freshness deadline. Failed v4 is never a valid published target. Future states,
mixed rows and unknown values are invalid. Instrumented quota version distinguishes equal
business values across repeated states. A report with any wrong row is one incorrect report.

Primary error rate is **incorrect returned reports / all returned reports**. Also show the
same numerator over all offered arrivals. Query exceptions, dropped arrivals, correct-but-stale
reports and correct/fresh/under-two-second reports are separate counts. Errors/drops stay in
the offered-work denominator; a fast wrong answer never qualifies. Report each query family
separately because an all-territory report can detect more affected customers than a single-
territory report. Do not interpret report error rate as cell error rate or platform outage rate.

Preserve per-run and pooled rates, raw bad reports, request IDs, timings, payload versions,
SQL and update substep timings. Show fixed phases: baseline [0,60), normal updates [60,180),
failed attempt [180,190), retry and after [190,240), later update [240,300). Separately show
all traffic before versus after the injected failure; do not call the overall result a
natural customer failure probability. One failed attempt among five is deliberately injected.

Retain the original 2-second response / 30-second publication targets. Report median/p95 of
all completed responses, with the correctness fraction alongside them. Publication confirmation
requires two consecutive current all-territory reports ordered by actual start, using the
later completion. This 1 Hz observation is a bound, not exact visibility latency. Missing
confirmation is a failed target, not a reason to discard a run. No p99 or population-level
statistical significance claim from three repetitions.

Independent modes may end with incorrect data; final state and conservation are recorded.
That is a measured outcome, not a process error. Immutable fact conservation and baseline
oracle agreement are mandatory. Phase-specific error percentages are conditional on this
schedule, 50/50 report mix and sampling rate; short inconsistency windows can go unobserved.

## Fixed execution order

1. Repetition 1: SF transaction, CH direct, SF independent, CH publication.
2. Repetition 2: CH publication, SF independent, CH direct, SF transaction.
3. Repetition 3: CH direct, SF transaction, CH publication, SF independent.

The declared order changes position and pairing but is not a fully balanced randomized
experiment. No overlap between timed runs or unrelated diagnostics. Contemporary paired
ClickHouse modes supply the coordination/performance comparison; do not subtract the old
pilot's latencies to claim overhead. Each new run records identical critical source hashes.

## Budget, retention and reporting

Only existing trial services; $0 authorized out-of-pocket spend. Six Snowflake five-minute
windows imply about 0.675 compute credits before preparation/diagnostics at the saved Gen2
rate. At the prior 0.51-credit monitor observation, substantial headroom remains below the
2-used-credit preflight guard. Recheck the monitor before every Snowflake run. Fixed ClickHouse
capacity stays unchanged; an approximately one-hour matrix plus setup/idling is small relative
to the previously observed trial allocation. Actual current account balances/rate remain
unverified and must not be invented. No service upgrade or paid external resource.

Per-run ten-minute guard plus 660-second process timeout. Suspend Snowflake standard compute
after each run/diagnostics; Interactive unused. ClickHouse retains configured 15-minute idling.
Fresh dimensions and history remain for audit; retained storage and idle tails are additional
experiment consumption. Never poll idle status with SQL and then claim the service stayed idle.

Keep original runners/results, this matched suite, all unsuccessful executions and protocol
amendments. Post-run history reconciliation happens outside timing. Public pricing models
remain provisional and separate from actual billing. No automated publishing or external notification during execution.

Sources: [Snowflake transactions and failed statements](https://docs.snowflake.com/en/sql-reference/transactions),
[ClickHouse transaction scope](https://clickhouse.com/docs/concepts/features/operations/insert/transactions),
the prior [capability findings](atomic-publication-findings-v1.md) and
[coordinated performance protocol](correct-report-performance-protocol-v1.md).
