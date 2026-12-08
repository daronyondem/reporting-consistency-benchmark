# Snowflake vs. ClickHouse: Keeping business reports consistent through failed updates

*Out-of-the-box multi-table refreshes corrupted 93.3% of live ClickHouse reports during a failed step—and building DIY version pinning in application SQL erased ClickHouse's speed lead.*

A sales dashboard can show 200% target attainment even when the correct answer is 100%. All it takes is a customer reassignment becoming visible before its matching quota update.

We tested how Snowflake and ClickHouse Cloud handled that boundary while reports ran continuously and one update per run failed midway through. Snowflake's native transaction implementation returned **1,800 reports with zero consistency violations** (`0.00%`) using a single standard `JOIN`. ClickHouse Cloud rejected `BEGIN TRANSACTION` (`Code 48: NOT_IMPLEMENTED`); its direct writes corrupted **93.3% of reports (`56 / 60`)** during the failed-refresh window. Eliminating those violations in ClickHouse required building a custom publication ledger, rewriting every report into a two-query version-pinned path, and absorbing a **+61.4% (+111.1 ms) median latency penalty**—leaving Snowflake **6.7% faster at the median** (`272.4 ms` vs. `292.0 ms`) while ClickHouse held the tighter `p95` tail (`320.0 ms` vs. `464.4 ms`).

![When a two-table refresh fails: 93.3% wrong reports—or a +61.4% DIY coordination tax](figures/reporting-consistency-overview.jpg)

*Three five-minute repetitions per configuration (1,800 reports per mode). Left: 10-second report error rates across the 300-second run. Right: median client report response times, showing how DIY coordination erases ClickHouse's uncoordinated speed advantage. Full four-mode controls and tail metrics appear in the [matched-suite report](consistency-suite-results-v1.md) ([reproducible SVG source](figures/consistency-story-v3.svg)).*

## The business rule: customers and quotas move together

Consider a manager whose customers generated $1 million in revenue against a $1 million target. A reorganization doubles both the revenue assigned to that manager and the target. The completed change still shows 100% attainment. If only the customer change becomes visible, the dashboard shows $2 million against the old $1 million target: 200%. If the quota update fails, that misleading picture persists until someone repairs the pipeline—whether that takes ten seconds or until Monday morning.

These amounts are illustrative. Our benchmark applies the same rule to reports joining the previous 90 days of sales to each customer's current territory and that territory's quota. Each refresh reassigns 10,000 customers and updates 100 territory quotas. Readers may see the previous complete state while work is underway; each successful refresh must become visible within a 30-second freshness target.

## A benchmark that checks the answer

We used one million immutable sales, 100,000 customers, and 100 territories. Four reader connections served two scheduled reports per second—alternating all-territory and single-territory queries—while a separate writer applied changes. Each configuration ran three five-minute repetitions.

Every run included four successful refreshes (`60 s`, `120 s`, `190 s`, `240 s`) and one deliberately failed attempt (`180 s`). At `180 s`, the writer updated customer assignments and then issued an invalid-column statement at the quota-write step. Ten seconds later (`190 s`), our harness retried the same business changes so we could measure both failure exposure and recovery. Successful writes ran consecutively with no artificial pause between statements.

Correctness was checked independently of either database. A [deterministic SQLite oracle](../scripts/territory_data.py) supplied expected sales totals, and the [reference builder](../scripts/publication_workload.py) combined them with expected quotas and publication versions. Integer-cent values allowed exact cell-by-cell comparisons. Every report was checked against the permitted complete states and the freshness deadline, so a fast query returning mixed data could never pass as a valid benchmark result.

The [protocol](consistency-suite-protocol-v1.md) and measured code were frozen before timing. All twelve runs and 7,200 report outcomes are preserved, and all 9,000 timed report SQL calls and twelve injected failures were reconciled against server query logs in the [matched-suite technical report](consistency-suite-results-v1.md).

## Why a "3.56% overall error rate" hides a 93.3% failure-window outage

Averaged across an entire five-minute run—where 290 of the 300 seconds had no failed update—ClickHouse's direct implementation returned **64 inconsistent reports out of 1,800 (`3.56%`)**, including 57 with mixed business numbers matching neither complete state and 7 single-territory projections that failed the publication-version contract.

Looking at the run timeline exposes why whole-run averages understate the problem:

- **During the failed-refresh window (`180–190 s`), `56 out of 60` ClickHouse reports (`93.3%`) returned corrupted territory numbers.** The error window ended after ten seconds only because our benchmark harness immediately executed a clean retry at `190 s`. In a production schedule where a broken dbt or Airflow step waits 30 minutes or overnight for intervention, nearly every executive query during that window reads half-applied business data.
- **Even normal updates leaked partial states:** During ordinary, non-failing consecutive writes (`60–70 s` and `240–250 s`), `3.3%` of ClickHouse direct reports caught the brief gap after the customer insert completed and before the quota insert landed.
- **Control confirmation:** Running a matched **Snowflake independent-write control** (`AUTOCOMMIT = TRUE`, no `BEGIN`/`COMMIT`) produced **74 violations out of 1,800 (`4.11%`, and `85.0%` during `180–190 s`)**. That control proves the root cause is the absence of a multi-table transaction boundary, not engine calculation errors.

## Snowflake puts the boundary inside the transaction

Snowflake grouped the customer `MERGE` and quota `UPDATE` inside one explicit transaction. The writer committed after both succeeded and explicitly rolled back the failed attempt. The abbreviated control flow below uses named SQL variables in place of generated SQL; the [measured implementation](../scripts/consistency_suite_workload.py) also records and verifies the expected injected error:

```python
db.execute("BEGIN TRANSACTION")
try:
    db.execute(customer_merge_sql)  # Reassign 10,000 customers.
    db.execute(quota_update_sql)    # Update 100 territory quotas.
    db.execute("COMMIT")
except Exception:
    db.execute("ROLLBACK")
    raise
```

The application makes the commit-or-rollback decision, and Snowflake enforces cross-table isolation and cleanup. (In Snowflake, a failed statement inside an explicit transaction does not automatically roll back earlier statements in that transaction—explicit `ROLLBACK` is required; see [Snowflake transaction semantics](https://docs.snowflake.com/en/sql-reference/transactions).)

Because consistency lives in the storage and transaction engine, readers execute **one plain SQL `JOIN`** over the sales, customer, and quota tables. Standard BI tools, semantic layers, and ad-hoc analysts query the tables directly with zero custom version logic, and failed batches leave **zero orphan rows** behind.

## What the DIY ClickHouse publication layer actually costs to build and run

Because the tested ClickHouse Cloud service rejected native multi-statement transactions (`Code 48: Transactions are not supported`; see the [capability probe](atomic-publication-findings-v1.md)), reaching `0` violations required rebuilding transaction visibility in application and query logic:

1. **Append-only version staging:** Instead of updating in place, every refresh appends `+10,000` customer rows and `+100` quota rows tagged with a batch version. When batch `v4` fails at the quota step, its **10,000 uncommitted customer rows remain permanently in the customer table**.
2. **Custom publication ledger (`_published`):** A third table tracks which batch IDs succeeded across both dimensions. Failed refreshes withhold the marker.
3. **Two-query reader + rewritten `argMax` SQL:** Before every report, the [reader](../scripts/publication_workload.py) queries `_published` to pin the committed version set, then rewrites the report SQL to evaluate `argMax(..., version) WHERE version IN (...)` on both tables. Any BI tool, notebook, or SQL agent querying the base tables without that two-step protocol silently reads uncommitted or aborted rows.

![What it takes to guarantee 0% inconsistent reports](figures/reporting-consistency-architecture.jpg)

*Architectural and measured 5-minute footprint comparison from the matched consistency suite ([reproducible SVG source](figures/consistency-architecture-v4.svg)).*

Across each five-minute run, the operational difference was concrete and measurable:

| Dimension (measured per 5-min run / 3-run suite) | Snowflake Native Transactions | ClickHouse + DIY Publication Layer |
| --- | --- | --- |
| **Multi-table transaction support** | Native `BEGIN` / `COMMIT` / `ROLLBACK` | Rejected (`Code 48: NOT_IMPLEMENTED`) |
| **Inconsistent reports returned** | **0 / 1,800** (`0.00%`) | **0 / 1,800** (`0.00%`) |
| **Tables & SQL calls for 1,800 reports** | **2 tables · 1,800 SQL calls** (`1` plain `JOIN`/report) | **3 tables (+1 ledger) · 3,600 SQL calls** (`2×` round-trips) |
| **BI & ad-hoc SQL compatibility** | Direct queries on base tables are safe | Every reader must implement version lookup + `argMax` filter |
| **Customer rows after 5 updates (5 min)** | **100,000 rows** (`0` dead rows from failed batch) | **150,000 rows** (`+50%`, incl. `10,000` dead failed rows) |
| **Active dimension footprint after 5 min** | `303 KB → 315 KB` (`+4%`) | `133 KB → 593 KB` (**`4.5×` bytes**; requires custom retention/cleanup) |
| **Median report response** | **272.4 ms** (`6.7%` faster than coordinated CH) | **292.0 ms** (`+61.4%` slower than uncoordinated CH's `180.9 ms`) |
| **95th-percentile (`p95`) & confirmation** | `464.4 ms` p95 · `4.45 s` median confirmation (`1,799 / 1,800` ≤ 2 s) | `320.0 ms` p95 · `2.79 s` median confirmation (`1,800 / 1,800` ≤ 2 s) |

Using a separate version lookup per report is an explicit design choice in this benchmark, not proof that every ClickHouse deployment requires two round-trips. Folding the ledger check into a subquery, caching version sets within freshness bounds, or remodeling separate business entities into a single denormalized table for atomic block insertion (within ClickHouse's [single-table, single-block insert guarantees](https://clickhouse.com/docs/concepts/features/operations/insert/transactions)) are credible alternatives—each trading off schema normalization, BI ergonomics, or freshness complexity.

## Latency once both systems are held to the same correctness bar

Uncoordinated ClickHouse is fast (`180.9 ms` median), which is the number single-query benchmarks typically showcase—but in a multi-table refresh workflow, a `180.9 ms` query that reports `200%` attainment instead of `100%` fails the business contract.

Once ClickHouse carries the publication lookup and version filtering required to return **correct** reports through failed updates, its median latency rises **61.4%** (`+111.1 ms`, to **292.0 ms**). Against that valid comparison, Snowflake's native transaction path delivered a **272.4 ms** median—winning all three paired repetitions (`280.9`, `264.8`, and `269.5 ms` vs. `294.2`, `286.8`, and `296.5 ms`) with a single ordinary SQL query. Coordinated ClickHouse retained the tighter `p95` (`320.0 ms` vs. `464.4 ms`, measured from a Washington macOS client to AWS `us-east-1` across Snowflake Gen2 X-Small and two 16 GiB / 4 vCPU ClickHouse Cloud replicas, warm data, result caches off). Neither platform is declared a universal speed or cost winner across all workloads.

## Keep the business rule in the database, not in every dashboard

When business metrics depend on related tables changing together, pushing transaction coordination out of the database doesn't make the problem disappear—it pushes MVCC tables, dead-row cleanup, extra round-trips, and custom version filters into your data pipelines and BI queries, while giving back the latency advantage you set out to gain.

Snowflake keeps that boundary inside a native transaction: commit the complete business change or roll it back cleanly, and let every report run one ordinary `JOIN`. See the [reproduction guide](reproduce-consistency-suite.md) for the complete source code, deterministic dataset generator, and raw server-reconciled evidence needed to audit or repeat every run.
