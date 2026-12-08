# Coherent report performance: frozen protocol v1

Declared before timed cloud execution, September 29, 2026 UTC.
Implements [the proposal](correct-report-performance-proposal-v1.md). No outcome assumed.

## Workload and order

- Existing immutable 1M sales; fresh isolated 100k-customer and 100-quota tables per run.
  Same deterministic inputs, quota formula and independent SQLite totals as the capability
  probe. Original tables remain read-only. No new cloud services or sizing changes.
- Six 300-second runs in order: Snowflake 1, ClickHouse 1, ClickHouse 2, Snowflake 2,
  Snowflake 3, ClickHouse 3. This alternates which platform goes first within each pair;
  it is not a randomized or perfectly balanced order with three pairs.
- 2 report arrivals/second, 600 per run; 4 independent reused reader connections and one
  dedicated writer. No client queue. Drop if all readers busy or dispatch >250 ms late.
- Equal alternating report mix: all-territory attainment (100 rows) and single-territory
  attainment (one row). All-territory report every second supplies publication observations.
  Single-territory IDs are a shuffled permutation of 1..100 repeated three times; seed
  20260928 + repetition, identical for the two platforms in that repetition.
- Report columns: territory, sales count, revenue cents, quota cents, quota publication
  version. The final version column is benchmark instrumentation to detect stale reports
  when business values recur. Exact expected results checked for every returned row.
- Warm each reader with both query shapes outside timing. Result caches disabled, data
  caches warm, same Washington Mac / AWS us-east-1 network path. Per-statement timeout 30 s,
  Snowflake queue timeout 10 s; client response includes transport, parsing and normalization.

## Change schedule

| Nominal seconds | Version | Action | Complete business state |
|---:|---:|---|---|
| Before timing | 1 | Baseline | Original assignments and quotas |
| 60 | 2 | Publish | 10% reassignment and new quotas |
| 120 | 3 | Publish | Original assignments and quotas |
| 180 | 4 | Inject invalid-column SQL after customer write; abort | Keep version 3 |
| 190 | 5 | Retry with a fresh version and publish | Reassignment and new quotas |
| 240 | 6 | Publish | Original assignments and quotas |

10k customer writes per attempt and 100 quota writes per successful attempt. Failed version 4
also changes one customer absent from successful batches (replace one of its 10k keys),
so that later success cannot silently make a failed-only change visible. Baseline/state
formula and inputs are unchanged. Invalid-column SQL must fail with the expected vendor
code (Snowflake 904, ClickHouse 16); other errors remain unexpected failures. Writer performs
no artificial report checkpoints or sleeps between writes. Scheduled reader traffic proceeds
independently. Preserve actual updater start/finish times and dispatch delay. Abort further
updates on an unexpected writer error; do not silently reschedule into a different workload.

Snowflake uses BEGIN, MERGE, UPDATE, COMMIT and explicit ROLLBACK on failure. ClickHouse
uses the previously passing append-only histories, committed-version ledger, pinned exact
version set per report and sequential-consistency reads. Include both ClickHouse read calls
in client timing. This is a comparison of these implementations, not proof that no faster
ClickHouse design exists. Do not change the implementation between recorded repetitions.

## Outcome definitions

- Correct result: exact match to one known complete successfully publishable version,
  submitted before that report completed. Version 4, mixed cells, unknown versions or results
  from a change not yet submitted are invalid. Retain actual rows for invalid results and
  hashes/observed versions for every other response. Dropped/error requests remain visible.
- Fresh enough: a report must include at least the most recent successful-target version
  whose actual submission was 30 s or more before the report's actual start. Baseline 1 before
  the first deadline. Failed version 4 is never a target. If a scheduled update never starts,
  that refresh fails the contract independently of report freshness classification.
- Response target: at least 95% of all 600 offered requests complete within 2 s of the scheduled
  arrival. A qualifying report also meets correctness and freshness. Report both rates.
- Publication bound: completion of two consecutive all-territory requests showing the new
  exact version, ordered by actual starts, minus actual submission. Primary sampling 1 Hz.
  Use the later completion for out-of-order responses; errors/drops interrupt confirmations.
  Never call this exact commit visibility latency. Record first observation and later
  regressions. Each successful refresh must achieve confirmation within 30 s of submission.
- Failure recovery: retain correct version 3 while version 4 fails; measure version 5 from its
  own submission, and also elapsed time from the failed attempt's submission to version 5
  confirmation. The latter explicitly includes the imposed 10 s retry schedule. Do not call
  this a measured outage or natural automatic retry policy.
- Show median/p95 for all completed reports and separately by query shape and fixed phases:
  baseline [0, 60), normal changes [60, 180), failure/retry [180, 220), later operation [220, 300).
  Show per-run samples, correctness, errors/drops, scheduler lag, client CPU, statement IDs,
  server telemetry and resource state. No p99 or production-tail confidence claim.

## Budget, boundaries and evidence

- Existing trial services only, $0 out-of-pocket. Snowflake monitor must show <2 used
  credits before each run; monitor quota 10 is retained. Suspend standard compute on exit;
  do not use Interactive compute. Each run capped at 10 minutes including preparation, subject
  to bounded connector timeouts. Stop the matrix on unexpected run/setup/cleanup failure.
- No extra paid runner/storage or automated external notification. Current ClickHouse plan/rates remain
  to be verified; pre-experiment console trial balances substantially predate this stage. Preserve that
  uncertainty. These small fixed configurations and runtimes stay within the existing trial
  allocation; record metering rather than treating trial-funded consumption as free.
- Drain in-flight work after the last arrival; timed resource window lasts at least 300 s and
  extends through any measured request/update completion. Record setup/warmup separately.
  No immediate drop of evidence tables. Final validation and telemetry occur outside timing.
- Save JSON plus incremental sanitized JSONL events, UTC boundaries, protocol/source/data
  hashes, versions, SQL/query IDs, DDL and cleanup. Preserve every failed attempt. A harness
  correction requires a documented amendment and distinct result identity, never overwrite.
- Price/usage analysis follows the proposal. Model continuous-serving intervals separately
  from total experiment charges (including setup and alternating-vendor idle gaps). Include
  all replicas and applicable overhead. Do not manufacture engineering-cost savings or use
  this short test to infer long-term storage/compaction cost. Report any unpriced dimensions.
