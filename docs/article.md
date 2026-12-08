# Snowflake vs. ClickHouse: Keeping business reports consistent through failed updates

*Native transactions kept customer assignments and sales quotas aligned, with a single-query report path.*

A sales dashboard can show 200% target attainment even when the correct answer is 100%. All it takes is a customer reassignment becoming visible before its matching quota update.

We tested how Snowflake and ClickHouse Cloud handled that boundary while reports continued and one update deliberately failed in each run. Snowflake's native transaction implementation returned 1,800 reports with zero observed consistency violations. Our ClickHouse implementation achieved the same zero-violation result only after adding an application-managed publication ledger and version filter—at a 61.4% increase in median report latency.

With both implementations meeting the consistency requirement, Snowflake delivered a 6.7% lower median report response time while ClickHouse held the tighter 95th-percentile tail. The core architectural difference was keeping multi-table coordination inside a native database transaction so reports could use a single, ordinary joined query.

## The business rule: customers and quotas move together

Consider a manager whose customers generated $1 million in revenue against a $1 million target. A reorganization doubles both the revenue assigned to that manager and the target. The completed change still shows 100% attainment. If only the customer change becomes visible, the dashboard shows $2 million against the old $1 million target: 200%. If the quota update fails, that misleading picture can persist until repaired.

These amounts are illustrative. Our benchmark applies the same rule to reports joining the previous 90 days of sales to each customer's current territory and that territory's quota. A refresh changes 10,000 customer assignments and updates the quota table. Readers may see the previous complete state while work is underway; each successful refresh must become visible within a 30-second freshness target.

## A benchmark that checks the answer

We used one million immutable sales, 100,000 customers, and 100 territories. Four reader connections served two scheduled reports per second—alternating all-territory and single-territory queries—while a separate writer applied changes. Each configuration ran three five-minute repetitions.

Every run included four successful refreshes and one deliberately failed attempt. At 180 seconds, the writer changed customer assignments, then issued an invalid-column statement at the quota-write step. Ten seconds later, it retried the same business changes. Successful writes ran consecutively, with no artificial pause between them.

Correctness was checked independently of either database. A [deterministic SQLite oracle](../scripts/territory_data.py) supplied expected sales totals, and the [reference builder](../scripts/publication_workload.py) combined them with expected quotas and publication versions. Integer-cent values allowed exact cell-by-cell comparisons. Every report was checked against the permitted complete states and the freshness deadline, so a fast query returning a mixed state could not pass.

The [protocol](consistency-suite-protocol-v1.md) and measured code were frozen before timing. All twelve runs and 7,200 report outcomes are retained, including a Snowflake independent-write control. Afterward, we reconciled all 9,000 timed report SQL calls and twelve injected failures against server query logs. The [matched-suite technical report](consistency-suite-results-v1.md) links the full audit.

## Independent writes exposed incomplete reports

The direct ClickHouse implementation wrote customer versions and quota versions separately, and reports selected the latest values from each table. When the customer write succeeded and the quota write failed, readers combined new ownership with old quotas.

Under this failure schedule, direct ClickHouse returned **64 consistency violations out of 1,800 reports (3.56%)**. Of those, 57 contained mixed business values matching neither complete intended state, and 7 had business values that happened to match a complete single-territory projection while failing the declared publication-version check.

To confirm that the issue stems from uncoordinated multi-table writes rather than engine arithmetic, we ran a matched **Snowflake independent-write control** using the same `MERGE` and `UPDATE` statements with `AUTOCOMMIT` enabled and no transaction block. It produced a comparable **74 violations out of 1,800 reports (4.11%)**, including 65 with mixed business values.

Most violations occurred during the injected failure: 56 of the 60 reports scheduled across ClickHouse's three ten-second failure windows (and 51 of 60 in the uncoordinated Snowflake control) violated the requirement, with the remaining violations occurring briefly between normal consecutive writes or during the retry. The [phase-by-phase results](consistency-suite-results-v1.md) retain every observation. Although the retry restored a valid final state in all runs, inspecting only final table state would have missed the inconsistent reports already served to readers.

## Snowflake puts the boundary inside the transaction

Snowflake grouped the customer `MERGE` and quota `UPDATE` inside one explicit transaction. The writer committed after both succeeded and explicitly rolled back the failed attempt. The abbreviated control flow below uses named SQL variables in place of the generated statements; the [measured implementation](../scripts/consistency_suite_workload.py) also records and validates the expected injected error:

```python
db.execute("BEGIN TRANSACTION")
try:
    db.execute(customer_merge_sql)  # Reassign the customers.
    db.execute(quota_update_sql)    # Update their territories' quotas.
    db.execute("COMMIT")
except Exception:
    db.execute("ROLLBACK")
    raise
```

The application makes the commit-or-rollback decision, and Snowflake enforces cross-table visibility at the transaction boundary. (In Snowflake, a failed statement inside an explicit transaction does not automatically roll back earlier statements in that transaction—explicit `ROLLBACK` is required; see [Snowflake transaction semantics](https://docs.snowflake.com/en/sql-reference/transactions).)

Readers run a single joined `SELECT` over the sales, customer, and quota tables with no publication ledger or list of approved versions. All **1,800 Snowflake reports** passed the consistency check (`0.00%` violations), and all twelve successful refreshes were confirmed within the 30-second target.

## What the ClickHouse publication layer adds

The ClickHouse Cloud service we tested rejected a native multi-statement transaction probe (`Transactions are not supported`; see the [capability probe and evidence](atomic-publication-findings-v1.md)). We implemented coordination using append-only versioned customer and quota tables plus a committed-version publication ledger. The writer stages both sets of rows, then appends a committed-version marker only after both writes succeed. A failed refresh receives no marker.

Before each report, the [reader implementation](../scripts/publication_workload.py) fetches the exact set of published versions and uses that pinned set to filter both customer ownership and territory quotas. This keeps both dimensions aligned and excludes failed versions even after subsequent batches are published.

Using a separate lookup to pin one publication set per report is a concrete design choice rather than an intrinsic two-request requirement for every ClickHouse workload. Folding the version lookup into a single query, caching publication metadata within freshness bounds, or consolidating both entities into a single table for atomic block insertion (within ClickHouse's documented [single-table, single-block insert guarantees](https://clickhouse.com/docs/concepts/features/operations/insert/transactions)) are credible, untested alternatives—each subject to the same consistency checks.

The coordinated ClickHouse implementation passed all **1,800 consistency checks** (`0.00%` violations). The diagram below contrasts where each tested design places the consistency boundary.

![Where the reporting consistency rule lives](figures/consistency-architecture-v4.svg)

*The two coordinated implementations tested in the benchmark. SQL-call counts describe each report request; writer operations are tracked separately.*

## The response time of a consistent report

We timed complete client report requests—including ClickHouse's publication lookup and version filtering—from a macOS client in Washington against services in AWS `us-east-1`, so network round trips and connector behavior are part of the measured path. Snowflake used an Enterprise standard Gen2 X-Small warehouse and transient tables; ClickHouse Cloud used two fixed replicas, each with 16 GiB RAM and 4 vCPUs. Data caches were warm and query-result caching was disabled on both platforms. Hardware equivalence is not asserted.

![Consistent reporting through a failed business refresh](figures/consistency-story-v3.svg)

*Three five-minute repetitions per configuration, with one deliberately failed refresh per run. Full four-configuration controls, phase breakdowns, and tail latencies appear in the [matched-suite measurement notes](consistency-suite-results-v1.md).*

Adding publication coordination increased this ClickHouse implementation's median response time by **61.4%**, from **180.9 ms** to **292.0 ms**. Both ClickHouse modes used the same versioned `MergeTree` layout and `argMax` latest-value resolution; the coordinated mode added the manifest read, version filtering, and marker writes.

Against that coordinated ClickHouse path, Snowflake's median was **272.4 ms**—**19.6 ms (6.7%) lower**, with the lower median in all three paired repetitions (`280.9`, `264.8`, and `269.5 ms` for Snowflake versus `294.2`, `286.8`, and `296.5 ms` for coordinated ClickHouse). At the tail, coordinated ClickHouse held the lower `p95` (**320.0 ms** vs. **464.4 ms**), faster sampled two-report publication confirmation (**2.79 s** vs. **4.45 s** median bound), and `1,800 / 1,800` vs. `1,799 / 1,800` reports within the two-second target (one correct Snowflake response took `2.077 s`).

These measurements cover complete application paths rather than isolated engine execution, and they do not establish a universal coordination tax or an overall speed or cost winner. Together with the correctness controls, they clarify the architectural tradeoff: Snowflake delivered sub-300 ms median reports while keeping multi-table coordination inside its native transaction mechanism.

## Keep the business rule close to the data

When a reporting workflow depends on related business changes becoming visible together, Snowflake provides a direct implementation: commit the complete multi-table change or explicitly roll it back. Reporting queries can read the committed tables directly without reconstructing publication state in application SQL.

For this workload, that native transaction boundary kept failed updates out of reports and preserved a single-query read path. See the [reproduction guide](reproduce-consistency-suite.md) for the complete source code, deterministic dataset generator, and preserved run records needed to audit or repeat the experiment.
