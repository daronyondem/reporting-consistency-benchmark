# Territory and quota publication: bounded capability probe v1

Declared before cloud execution on September 29, 2026 UTC. This is a new hypothesis
after the first latency pilot favored ClickHouse. Those observations remain unchanged.

## Customer requirement and hypothesis

A territory reorganization changes customer ownership and the corresponding sales quotas.
A manager's attainment report must use one complete business state: old ownership with
old quotas, or new ownership with new quotas. A failed refresh must leave the last
published state available. Sales facts do not change. This is a batch analytics refresh,
not a test of high-frequency OLTP or a claim about consistency across separate dashboard queries.

Hypothesis: Snowflake can meet this requirement using ordinary related tables and a
native transaction, avoiding a custom publication protocol in report readers/writers.
This is an implementation/correctness advantage, not a predeclared latency or price win.

## Fixed scope

- Reuse the immutable 1M-row sales table from the completed pilot, read-only.
- Create isolated customer/quota tables under a fresh prefix, with the same original
  100k customers, 100 territories and 10k-customer reassignment file. Never replace pilot tables.
- Old quota in cents for territory t: 500,000,000 + t × 1,000,000.
  New quota: old quota + (t modulo 5 − 2) × 25,000,000.
  Quotas are synthetic, positive and are not derived from measured vendor performance.
- Report: per-territory sale count, revenue cents, and quota cents. These are the exact
  numerator/denominator for attainment; avoid rounding-dependent comparisons.
- Expected results derive from the independently computed SQLite totals in the original
  oracle, with the deterministic quota formula. Check that old, new and mixed states differ.
- One writer and one independent reader, synchronous checkpoints between writes. Readers
  operate while the writer's transaction/publication is open, but this is deliberately
  scheduled interleaving, not a randomized concurrent throughput test.
- Three successful publications, alternating state, interleaved with three injected SQL
  failures. Failure attempts target the opposite state. Failed versions must remain excluded
  after later successes, including updates to a sentinel customer touched only by failed batches.
- Checkpoint before change, after customer write, after quota write (successful attempts),
  after injected failure, and after commit/abort. Poll completed publication at most five times
  with 250ms between attempts; preserve every attempt. No statistical latency claim.
- Per-statement timeout 30s, ten-minute total guard, existing trial-funded resources only.
  Check Snowflake monitor <2 used credits before DML; suspend standard compute finally.
  Do not activate Interactive compute, resize services, change account settings or add services.

## Implementations and fair comparison

1. **Snowflake native:** baseline ordinary transient tables; BEGIN, customer MERGE, quota
   UPDATE, COMMIT. On the controlled invalid-column error, explicitly ROLLBACK. A failed
   statement alone does not automatically abort the transaction. No DDL inside transactions.
   Report is one SELECT joining both dimensions and immutable sales. READ COMMITTED and
   default cross-session settings are retained; complete old state may remain visible briefly
   after commit. This probe does not establish linearizability or multi-query snapshot isolation.
2. **ClickHouse capability:** try BEGIN TRANSACTION and, only if it succeeds, ROLLBACK.
   Preserve actual error/settings/engines. Do not enable experimental server settings.
3. **ClickHouse publication alternative:** append-only versioned customer and quota tables
   plus a committed-batch table. Stage changed rows, then publish a batch marker only after
   both writes acknowledge. Reader first pins the committed version set, then reports the
   latest value per key among those exact versions. Explicit sequential-consistency reads
   on SharedMergeTree prevent reading a publication marker followed by stale staged data.
   Failed batches are never published. Keep histories in MergeTree, not a replacing table
   that could discard the last published value during background merges. Single writer,
   unique batch versions; no full 100k-row snapshot per update is required.
4. **ClickHouse diagnostic only:** at the customer-write checkpoint also read latest values
   without publication filtering. This exposes why independent writes alone do not meet
   the new requirement. It is not presented as the recommended implementation or a generic
   ClickHouse failure rate.

Additional credible alternative: put both entity types in a single table and one atomic
insert block, with a suitable report/view. ClickHouse documents atomicity for one block in
one partition/table. This probe does not exclude that redesign or establish the minimum
possible ClickHouse complexity. Keep the final claim specific to native multi-table DML.

## Evidence and limitations

Record all successful/failed SQL, query IDs when available, settings, DDL, result cells,
expected states, phase timings, hashes, cleanup and credit-monitor observations in JSON.
Do not turn intentionally prolonged checkpoint gaps into natural production failure rates.
Client timings include cross-region request/response and checkpoint work; they are diagnostic.
No process kill, network partition, ambiguous commit acknowledgment, multi-writer conflict,
retry idempotency, archival/compaction policy, or vendor-recommended production design is
validated here. Unpublished ClickHouse rows remain as recorded staging evidence.

## Primary sources checked before execution

- [Snowflake transactions](https://docs.snowflake.com/en/sql-reference/transactions)
- [ClickHouse insert atomicity and experimental transactions](https://clickhouse.com/docs/concepts/features/operations/insert/transactions)
- [ClickHouse Cloud compatibility](https://github.com/ClickHouse/clickhouse-docs/blob/main/docs/cloud/guides/cloud-compatibility.md)
- [ClickHouse read consistency](https://github.com/ClickHouse/clickhouse-docs/blob/main/knowledgebase/read_consistency.mdx)
