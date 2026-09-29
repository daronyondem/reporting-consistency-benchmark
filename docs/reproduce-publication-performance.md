# Reproduce coherent-report performance

The saved results can be analyzed locally without accessing either cloud. Re-running the
workload consumes the configured services' credits. The experiment does not create a paid
load generator, change service sizing, or publish a repository.

## Analyze the saved run

From the repository root, install the locked measurement dependencies:

```sh
uv sync --locked
uv run --locked python scripts/territory_data.py --output data/territory_1m_v1
uv run --locked python scripts/analyze_publication_performance.py \
  --matrix results/publication-performance/20260929T021444Z_matrix.json
```

The analyzer includes all six runs, recomputes outcomes from raw requests, checks source,
protocol, oracle and dependency-lock hashes, and verifies paired territory sequences.
It produces the results Markdown and analysis JSON. Post-run server evidence can then be
reconciled with `scripts/analyze_publication_telemetry.py`, passing the two saved
`*_snowflake_telemetry.json` and `*_clickhouse_telemetry.json` paths. This is also local.
Running the primary analyzer again regenerates its report; run the telemetry analyzer
afterward to restore its appended verification section.

The plotting script uses matplotlib in a separate environment so installing analysis tools
does not alter the benchmark's dependency lock. The exact plotting version used for the
saved figure (matplotlib 3.11.2) is recorded in `results/publication-performance/plot-environment.json`.
Run `scripts/plot_publication_performance.py` with that environment's Python to regenerate
the PNG and SVG in `docs/figures/`.

## Run a new experiment

1. Set up accounts, credentials and standard compute using the README. Match the saved
   edition, region, service sizes, versions and settings where possible; document any
   differences. Trial offers and vendor prices can change. Credentials remain outside Git.
2. Generate the original deterministic dataset and run both correctness loads using the
   README commands. The performance code expects the immutable cloud table
   `territory_1m_v1_sales` and local `data/territory_1m_v1/expected.json`. Existing originals
   can be reused; do not run the create-only load over existing objects.
3. Run the local tests and inspect the frozen performance protocol before spending credits.
4. Run the matrix below. Each invocation creates fresh dimension-table names and retains
   them for audit. Keep other cloud queries and local heavy workloads out of timed windows.

```sh
uv run --locked python -m unittest discover -s tests -v
uv run --locked python scripts/run_publication_matrix.py
```

The order is SF1, CH1, CH2, SF2, SF3, CH3. Each timed run lasts five minutes; preparation,
warming, validation and cleanup add time. Unexpected execution/cleanup failures stop the
matrix, while recorded contract failures remain scientific results. Incremental JSONL
preserves observations if a run is interrupted. Do not overwrite failed results.

After all timed work finishes, collect server evidence with the **new** matrix path:

```sh
uv run --locked python scripts/collect_publication_telemetry.py \
  --platform snowflake --matrix results/publication-performance/NEW_matrix.json
uv run --locked python scripts/collect_publication_telemetry.py \
  --platform clickhouse --matrix results/publication-performance/NEW_matrix.json
```

The collector refuses to query while the matrix is marked running. Query logs and billing
data may lag. It records missing/denied fields rather than treating them as zero. Telemetry
queries are experiment overhead and can resume compute or extend the ClickHouse idle tail.

Snowflake standard compute is explicitly suspended after each run and diagnostics. The
Interactive warehouse is unused. ClickHouse's observed idle setting is 15 minutes; SQL
polling itself can keep it awake. Retained data can continue incurring storage charges.
Full experiment consumption is distinct from the report's 900-second warm-serving model.

## Files that make the result auditable

- `docs/correct-report-performance-protocol-v1.md`: definitions frozen before execution.
- `scripts/publication_workload.py`: SQL, update/failure and publication implementations.
- `scripts/run_publication_performance.py`: fixed arrivals, result validation and metrics.
- `results/publication-performance/*_r[123].json`: raw requests, update timings, operation
  IDs, SQL, source/data hashes, DDL, settings, storage snapshots and cleanup state.
- Corresponding `.jsonl`: incremental execution journal, preserved alongside final JSON.
- Matrix JSON: every attempted repetition and process outcome.
- Telemetry JSON: database-side query evidence and available billing records.
- Analysis JSON: computed metrics with explicit links and hashes for all six run inputs.

The capability probe and original ClickHouse-favorable speed pilot remain in their own
folders and reports. They answer different questions and are not pooled into this matrix.
