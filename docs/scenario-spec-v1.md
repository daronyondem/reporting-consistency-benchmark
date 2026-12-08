# Customer reassignment experiment — selected scenario, pilot protocol v1

Defined on September 28, 2026 Pacific to focus on multi-table reporting consistency rather
than a mixed heavy-query workload. This document freezes the first correctness pilot, not the
later performance study. Record any change and its reason before a subsequent run.

## Business and data contract

Report historical sales for each manager's **current** customer portfolio. There is one
manager per territory in this simplified model. A customer's reassignment must move all
their historical sales to the new portfolio; historical-at-sale ownership is outside scope.

- 1,000,000 immutable sales, 100,000 customers, 100 territories, seed 20260928.
- Day offsets 0–89 represent a fixed synthetic 90-day window; 60–89 is the last 30 days.
- Sales amounts are integer cents. No floating point, nulls, refunds, FX, or duplicates.
- 80% of sale-generation draws target the first 20% of customers, uniformly within each
  group. Customer-to-territory assignments initially cycle through 1–100.
- Independently seeded 1% and 10% customer-reassignment batches; the small batch is a subset
  of the large batch. Every selected customer's destination differs from its original one.
- Both platforms load exactly the same compressed CSV artifacts, verified by SHA-256.

## Reports and independent checks

1. All-territory 90-day totals: order count and revenue, ordered by territory.
2. Current portfolio: top 20 customers by 30-day revenue, ties broken by customer ID.
3. Customer detail: daily 90-day totals with the current territory attached.

Parameter cases are recorded in the dataset manifest. Checks compare every returned cell
with an independent SQLite engine over the source files. A hand-calculated fixture tests
reassignment, date boundary inclusion, and ranking ties. Count and total revenue conservation
must hold in every phase. These checks cover the stated reports, not arbitrary possible SQL.

## Correctness sequence

Fresh uniquely named tables; initial load → original mapping → 1% change → reset changed
customers → 10% change → reset changed customers. Versions increase 1 through 5. Each phase
has at most five complete report-check rounds, with one second between unsuccessful rounds.
Record all mismatches; fail if the last allowed round has not converged. This tolerance is
a setup diagnostic, not a freshness measurement or a claimed customer SLA.

Snowflake uses ordinary transient tables, one standard Gen2 X-Small warehouse, result caching
disabled, and a single MERGE from integer VALUES per reassignment batch. No Interactive
warehouse is resumed. Fact loading uses an internal stage and COPY; staged files are purged.

ClickHouse uses a MergeTree fact table ordered by customer/day/sale and a versioned
ReplacingMergeTree customer table keyed by customer. Synchronous native inserts add changed
rows; every customer-table read applies FINAL before joining. No OPTIMIZE FINAL is forced.
This is a credible initial baseline, not the claim that it is ClickHouse's best configuration.
Dictionaries/updatable Join tables and other suitable supported alternatives remain tuning
candidates before any comparative conclusions. Capture actual settings and table engines.

## Bounds and costs

- Use existing trial accounts only. No external runner, object-storage account, or paid upgrade.
- 1M/100k row guard, 30-second server query limit, bounded client timeouts, no ClickHouse
  query retries, and a ten-minute phase-entry guard. This is not an OS-level kill timer;
  an in-flight bounded operation may complete after the deadline.
- Before Snowflake loading, require the existing monitor with fewer than 2 recorded credits
  used. Monitor metering can lag; its separate 10-credit quota remains the backstop.
- Explicitly suspend the standard warehouse in cleanup and verify state. Interactive stays
  suspended. ClickHouse retains the observed 15-minute idling policy; its idle tail counts.
- Record setup/loading/update operations and query IDs where the driver exposes them. Treat
  all elapsed values in this stage as diagnostics, never comparative benchmark latencies.
- Keep source-time account balances separate from actual metering. USD comparisons await
  verified applicable rates and billing attribution; free trials do not make usage cost zero.

## Subsequent performance protocol

After both platforms pass, choose scale through a bounded feasibility run. Hold report arrivals
steady across baseline, reassignment, and recovery. Predeclare query mix/parameters, fixed
arrival schedule, queue/drop behavior, repetitions, latency/freshness targets, warmup, and
stopping criteria. Record intended start, actual start, response, update submit/ack, error,
old/new/mixed result classification, and server query IDs. Two consecutive correct rounds
provide an observed convergence bound, with later regressions retained. Report polling
resolution, client/network limits, all serving/update/preparation costs, and errors. No winner
is assumed. The Mac's ability to generate load must be established before performance claims.

## Sources

- [ClickHouse ReplacingMergeTree](https://clickhouse.com/docs/reference/engines/table-engines/mergetree-family/replacingmergetree): version selection and FINAL correctness.
- [Snowflake MERGE](https://docs.snowflake.com/en/sql-reference/sql/merge): matching and updating the dimension.
- [Snowflake connector](https://docs.snowflake.com/en/developer-guide/python-connector/python-connector-api): request and file-loading interface.
