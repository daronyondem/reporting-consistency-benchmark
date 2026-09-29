# Reproduce the matched error-rate and coordination suite

The suite keeps both direct and coordinated implementations in the same runner, with one
frozen workload and validator. The earlier `publication_workload.py` and
`run_publication_performance.py` remain intact with their original results. This suite adds
a Snowflake independent-write control and a ClickHouse mode without publication metadata.

## Local analysis of saved results

Install the repository's locked runtime using `uv sync --locked`. Generated data is ignored
by Git, so on a fresh checkout first regenerate the deterministic input and independent
SQLite reference locally. This command does not contact either cloud:

```sh
uv run --locked python scripts/territory_data.py --output data/territory_1m_v1
```

After a matrix is complete:

```sh
uv run --locked python scripts/analyze_consistency_suite.py \
  --matrix results/consistency-suite/20260929T062909Z_matrix.json
uv run --locked python scripts/analyze_consistency_telemetry.py \
  results/consistency-suite/20260929T073254208192Z_snowflake_telemetry.json \
  results/consistency-suite/20260929T073254210510Z_clickhouse_telemetry.json
```

These commands read local files only. The analyzer requires all twelve declared runs; it
checks hashes, request sequences, stored response payloads, classifications and summaries.
Each file named by the chosen matrix must resolve to exactly one preserved run. It refuses
an incomplete matrix rather than silently selecting the successful-looking repetitions.

Run the primary analyzer before the telemetry analyzer; the latter appends reconciliation
to the generated report. `scripts/plot_consistency_suite.py` produces PNG/SVG figures using
the isolated plotting environment recorded in `plot-environment.json`; matplotlib is not
added to the measurement environment or its lockfile.

To recreate the figures from the saved analysis:

```sh
uv venv .bootstrap/plotting --python 3.12
uv pip install --python .bootstrap/plotting/bin/python matplotlib==3.11.2 numpy==2.5.3
.bootstrap/plotting/bin/python scripts/plot_consistency_suite.py
.bootstrap/plotting/bin/python scripts/plot_consistency_story.py
.bootstrap/plotting/bin/python scripts/plot_consistency_architecture.py
```

## Run the cloud workload again

First follow the main README's credential, account, dataset and immutable-fact setup.
The existing `territory_1m_v1_sales` cloud tables and `data/territory_1m_v1` local files
are prerequisites. Read the [protocol](consistency-suite-protocol-v1.md), confirm sufficient
trial allowance, match sizing/settings, and document any environment changes.

```sh
uv run --locked python -m unittest discover -s tests -v
uv run --locked python scripts/run_consistency_matrix.py
```

This runs three five-minute repetitions of each mode in the predeclared interleaved order.
Preparation, warming and cleanup add time beyond the hour of measured traffic. Every matrix
uses fresh dimension-table prefixes; existing runs and facts are preserved. A business
correctness failure is recorded and does not halt subsequent measurements. An unexpected
writer, setup or cleanup failure does stop the matrix. Preserve all attempt files.

Individual configurations are also directly runnable with a fresh prefix:

```sh
uv run --locked python scripts/run_consistency_performance.py \
  --mode sf_transaction --repetition 1 --prefix reproduction_sf_transaction_1
uv run --locked python scripts/run_consistency_performance.py \
  --mode sf_independent --repetition 1 --prefix reproduction_sf_independent_1
uv run --locked python scripts/run_consistency_performance.py \
  --mode ch_direct --repetition 1 --prefix reproduction_ch_direct_1
uv run --locked python scripts/run_consistency_performance.py \
  --mode ch_publication --repetition 1 --prefix reproduction_ch_publication_1
```

These individual commands are examples, not a replacement for the full declared matrix.
They consume trial resources and retain tables. Do not launch overlapping runs or add
diagnostic traffic during timing. After the matrix completes:

```sh
uv run --locked python scripts/collect_consistency_telemetry.py \
  --platform snowflake --matrix results/consistency-suite/20260929T062909Z_matrix.json
uv run --locked python scripts/collect_consistency_telemetry.py \
  --platform clickhouse --matrix results/consistency-suite/20260929T062909Z_matrix.json
```

The saved paths above reproduce the September 29 results. For a new cloud execution, use
its newly created matrix and telemetry paths instead.

Query-log/billing lag and unavailable fields are recorded. Telemetry can resume Snowflake
standard compute or extend ClickHouse's idle tail; it belongs to experiment consumption.
The runner suspends Snowflake standard compute on exit and never uses Interactive compute.
ClickHouse retains its observed 15-minute idle setting. Retained tables can incur storage
charges after compute stops. No subscription, GitHub remote, publication or email is created.

## Interpreting the two tests together

The first question is whether independently published table changes violate the business
contract. The second is how the implementations that preserve it perform. The independent
Snowflake control identifies the role of transaction grouping. ClickHouse direct and
publication share the same latest-value layout; publication adds the manifest and version
filter. The comparison describes this particular implementation, not a universal requirement
for all ClickHouse data models.

This suite retries the exact failed business payload. The earlier failed-only-sentinel probe
tests a separate adversarial case; its error observations must not be pooled into these rates.
Report ordinary-update and failure/retry phases separately. Incorrect reports, query exceptions,
dropped arrivals and stale results have different meanings and remain separate metrics.
