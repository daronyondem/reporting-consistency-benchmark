# A demonstrated Snowflake advantage: native publication of related analytics changes

Snowflake's native transactions kept territory ownership and sales quotas consistent
through successful refreshes and controlled failures. ClickHouse achieved the same report
correctness with an application-managed publication design. The demonstrated Snowflake
benefit is native atomic multi-table DML and rollback, with no publication ledger or
committed-version filtering in report queries.

This is a bounded capability finding in the tested cloud services. It does not establish
a Snowflake latency, throughput, cost, or general reliability advantage. The earlier
[pilot](pilot-results-v1.md), where ClickHouse returned reports faster, remains part of the evidence.

## Why this matters to the customer

A territory reorganization changes both who owns each customer and the corresponding
sales targets. A report using new assignments and old quotas can misstate attainment.
The requirement is to keep serving the last complete published state until the whole
refresh succeeds, and retain it if a refresh fails.

The new probe reused the original 1M immutable sales and 100k customers, adding 100
synthetic territory quotas in isolated tables. Each successful batch changed 10k
customer assignments and wrote the corresponding quota state. Three successful batches
alternated business states; three intervening failures exercised abort behavior. Readers
on an independent connection checked the report between writes and after publication
or abort. Exact results were compared against the original independent SQLite totals
and deterministic quota values.

This extension was declared **after seeing** the initial speed results and **before**
running this probe. It is a separate customer requirement, not a reinterpretation of
the original single-dimension experiment. See the [predeclared protocol](atomic-publication-protocol-v1.md).

## Observations

| Observation | Snowflake standard Gen2 XS | ClickHouse Cloud publication implementation |
|---|---|---|
| Successful publications | 3 | 3 |
| Controlled statement failures and aborts | 3 | 3 |
| Exact report checks passed | 25/25, first observation | 25/25, first observation |
| Mixed/unpublished state in supported reader | None observed | None observed |
| Immutable sales conservation | Passed | Passed |
| Publish related changes | BEGIN, two DML statements, COMMIT | Stage versioned rows in two tables, then append committed-batch marker |
| Handle the injected failure | Explicit ROLLBACK | Withhold marker; exclude failed version in readers |
| Report implementation | One ordinary joined SELECT | Pin committed version set, then joined SELECT using latest committed values |
| Extra publication ledger | None | One table in this implementation |

Snowflake's report stayed on the complete prior state after the customer MERGE and after
the quota UPDATE, then returned the new state after COMMIT. After a deliberately invalid
column statement, the application explicitly rolled back. A failed statement alone does
not automatically undo the other successful statements in a Snowflake transaction.

ClickHouse's reader used `select_sequential_consistency=1` and append-only SharedMergeTree
histories. It pinned **exact committed versions**, ending with `[1, 2, 4, 6]`. Failed versions
3, 5 and 7 were excluded. A customer touched only by failed batches helped detect leakage
of aborted changes after later successes. No full customer snapshot was copied per batch.
The final histories retained 160,000 customer rows, 400 quota rows and four commit markers;
these are implementation observations, not a storage-cost comparison.

An unfiltered ClickHouse diagnostic after the first customer write returned new ownership
with old quotas. Later diagnostics also included staged/aborted changes. These deliberately
scheduled reads illustrate why independent writes alone are insufficient; they are **not**
a production error rate or results from the recommended publication reader.

The corrected ClickHouse control-command probe returned server error **48**:
`Transactions are not supported. (NOT_IMPLEMENTED)`. The first attempt used the query
API, which appended `FORMAT Native` and caused syntax error 62. That first error did not
establish a transaction limitation. Both attempts are retained, and the command API fix
is in the reproduction code. No server settings were changed.

## What the evidence supports

The evidence supports a specific customer-facing argument: **Snowflake can publish a
related territory-and-quota refresh atomically using native transactions and ordinary
report queries, including explicit rollback after a failed step.** Our tested ClickHouse
design can meet the requirement, but places publication, failed-version exclusion and
history management in application logic.

Do not say ClickHouse cannot produce consistent analytics, lacks all atomic operations,
or necessarily needs our exact design. A consolidated entity table and one insert block
is another credible approach for a bounded batch. ClickHouse documents atomic insertion
within a single partition/table/block. That redesign was not tested here. No comparative
engineering hours, maintenance costs or minimum query count across all possible designs
have been established.

## Limits and next use

- This was scheduled interleaving with one writer and one reader, not a randomized load
  test. The 25 checks per platform include 100 territory rows each but are not independent
  statistical trials. All injected failures occurred after the customer write and before
  a valid quota write. Process crashes, ambiguous commits, multi-writer conflicts and
  production retry/compaction behavior remain untested.
- The single-report consistency contract does not promise a shared snapshot across separate
  dashboard queries. Snowflake's read-consistency parameter query returned no rows, so its
  account value was not verified. No parameter was changed; observed post-commit reads all
  matched immediately. This does not establish linearizability or general freshness bounds.
- Observed phase durations include deliberately inserted reader checkpoints and WAN calls.
  They must not be compared as natural publication latency. A performance follow-up needs
  a separately declared arrival pattern, parameter mix and repeated trials.
- Existing trial resources only. Snowflake's monitor displayed 0.08 credits before this
  probe and 0.10 afterward, subject to lag; these are not dollars or account balances.
  Both Snowflake warehouses were verified suspended afterward. Interactive was never used.
  ClickHouse's last capability request at about 01:38:59 UTC extends its configured
  15-minute idle tail. Final dollar attribution remains pending.

This finding supports the native-transaction architectural comparison. The next useful
measurement is performance while preserving this exact correctness contract, with both
supported implementations included. There is no basis to promise which will be faster.

## Evidence and reproduction

- [Snowflake raw checks, SQL, query IDs and cleanup](../results/atomic-publication/20260929T013556416045Z_snowflake.json), 01:35:56–01:36:41 UTC, September 29, 2026.
- [ClickHouse raw checks, settings and DDL](../results/atomic-publication/20260929T013707598031Z_clickhouse.json), 01:37:07–01:37:38 UTC.
- [Corrected native-transaction capability probe](../results/atomic-publication/20260929T013858238630Z_clickhouse_transaction_support.json), 01:38:58–01:38:59 UTC.
- [Publication probe code](../scripts/probe_atomic_publication.py) and [control-command probe](../scripts/check_clickhouse_transactions.py).

Raw records include source/protocol/data hashes and all returned report cells. Original
tables were read-only throughout; isolated probe tables remain for inspection. Use a new
prefix to reproduce; the scripts fail rather than overwrite existing tables.

```sh
uv run --locked python scripts/probe_atomic_publication.py --platform snowflake --prefix territory_atomic_v2
uv run --locked python scripts/probe_atomic_publication.py --platform clickhouse --prefix territory_atomic_v2
```

These commands consume trial resources. They assume the original deterministic dataset
and immutable cloud sales tables exist. Current source fixes the native command probe;
the first raw results retain their original source hashes and driver-format failure.

## Vendor documentation

- [Snowflake transaction, failed-statement and read-consistency semantics](https://docs.snowflake.com/en/sql-reference/transactions).
- [ClickHouse single-block insertion and experimental multi-statement transaction limits](https://clickhouse.com/docs/concepts/features/operations/insert/transactions).
- [ClickHouse Cloud compatibility](https://github.com/ClickHouse/clickhouse-docs/blob/main/docs/cloud/guides/cloud-compatibility.md).
- [ClickHouse read-consistency configuration](https://github.com/ClickHouse/clickhouse-docs/blob/main/knowledgebase/read_consistency.mdx).
