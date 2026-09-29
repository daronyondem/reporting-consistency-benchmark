# Snowflake and ClickHouse reporting-consistency benchmark

Reproducible source and evidence for a customer-territory reporting workload. The benchmark asks whether customer assignments and sales quotas remain consistent while reports continue through successful updates, a deliberately failed update, and a retry.

The matched suite compares four implementations on the same synthetic data and request schedule:

| Implementation | Consistency violations / reports | Median response | p95 response |
|---|---:|---:|---:|
| Snowflake native transactions | 0 / 1,800 | 272.4 ms | 464.4 ms |
| ClickHouse independent writes | 64 / 1,800 | 180.9 ms | 201.2 ms |
| ClickHouse publication coordination | 0 / 1,800 | 292.0 ms | 320.0 ms |
| Snowflake independent-write control | 74 / 1,800 | 272.2 ms | 426.7 ms |

These are observations from three five-minute runs per configuration, with one deliberately failed two-table refresh per run. They are not production error probabilities. The correctness metric includes publication version; the technical report separates mixed business values from version-only mismatches. Timings include a client in Washington, network round trips to AWS us-east-1, connectors, and query execution. Hardware equivalence is not asserted.

Snowflake's native transaction implementation kept reports consistent using an ordinary joined query. The tested ClickHouse publication design also kept reports consistent, using a publication ledger and pinned version filtering. Snowflake had the lower median against that coordinated implementation; ClickHouse had the lower p95 and faster sampled publication confirmation. One correct Snowflake report exceeded the two-second response target. The experiment does not establish an overall speed or cost winner.

## Read the evidence

- [Matched-suite results](docs/consistency-suite-results-v1.md): all twelve runs, error phases, per-run metrics, controls, and server reconciliation.
- [Frozen matched-suite protocol](docs/consistency-suite-protocol-v1.md): workload, failure schedule, definitions, and execution order.
- [Reproduce the matched suite](docs/reproduce-consistency-suite.md): local analysis and optional cloud execution.
- [Earlier coordinated benchmark](docs/coherent-report-performance-results-v1.md): six runs of the two coordinated designs, retained separately.
- [Atomic publication probe](docs/atomic-publication-findings-v1.md) and [initial pilot](docs/pilot-results-v1.md): earlier evidence, including results favoring ClickHouse.
- [Publication provenance](docs/publication-provenance.md): file hashes, historical source identifiers, and disclosed publication edits.

## Run locally without cloud credentials

The runtime uses Python 3.12 and the dependency versions in `uv.lock`. Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then:

```sh
uv sync --locked
uv run --locked python -m unittest discover -s tests -v
uv run --locked python scripts/territory_data.py --output data/territory_1m_v1
uv run --locked python scripts/analyze_consistency_suite.py \
  --matrix results/consistency-suite/20260929T062909Z_matrix.json
uv run --locked python scripts/analyze_consistency_telemetry.py \
  results/consistency-suite/20260929T073254208192Z_snowflake_telemetry.json \
  results/consistency-suite/20260929T073254210510Z_clickhouse_telemetry.json
```

These commands run local tests, regenerate the deterministic dataset and SQLite reference, and analyze preserved measurements. They do not contact either database. The analysis commands regenerate reports and analysis files; their generation timestamps can change. Run primary analysis before telemetry analysis to retain the report's appended reconciliation section.

The matched suite contains one million sales, 100,000 customers, and 100 territories. Each run schedules two reports per second through four reader connections and one writer. Exact integer-cent values and independently calculated expected states support per-response correctness checks. All 7,200 report outcomes and 9,000 timed report SQL IDs are preserved.

## Optional: prepare new cloud runs

Cloud execution requires your own Snowflake and ClickHouse services and consumes their resources. Saved measurements used Snowflake Enterprise standard Gen2 X-Small and ClickHouse Cloud with two fixed 16 GiB / 4 vCPU replicas, both in AWS us-east-1. Record any differences when reproducing the experiment.

1. Copy the structure of [the credential example](config/credentials.example.json) into `~/.config/snowflake-clickhouse-benchmark/credentials.json`. Enter credentials only in that local file, outside the repository; restrict the directory to mode `700` and the file to mode `600`.
2. Generate and register a Snowflake RSA key pair using [the identity template](sql/00_setup_identity.sql). Keep the private key outside Git.
3. Review [the environment setup SQL](sql/01_prepare_environment.sql) and run it in your dedicated Snowflake account with the required administrative permissions. It prepares the database, grants, warehouses, and a resource monitor. The monitor is not an all-in dollar cap.
4. Generate the local dataset and load the initial correctness tables with the commands below. These create-only operations must use a fresh environment; they intentionally fail rather than overwrite existing tables.

```sh
uv run --locked python scripts/check_connection.py --platform snowflake
uv run --locked python scripts/check_connection.py --platform clickhouse
uv run --locked python scripts/run_correctness.py \
  --platform snowflake --data data/territory_1m_v1 --prefix territory_1m_v1
uv run --locked python scripts/run_correctness.py \
  --platform clickhouse --data data/territory_1m_v1 --prefix territory_1m_v1
```

Then follow the [matched-suite guide](docs/reproduce-consistency-suite.md) or [earlier coordinated-benchmark guide](docs/reproduce-publication-performance.md). Both implementations remain in the suite. Do not run overlapping matrices or diagnostic traffic during timing. The runner suspends Snowflake standard compute on exit; retained data and idle periods can still consume resources. The [cost ledger](docs/cost-ledger.md) distinguishes historical observations, provisional rate models, and unresolved all-in billing.

## Repository layout

| Path | Contents |
|---|---|
| `scripts/` | Deterministic data/reference generation, database adapters, workload runners, analysis, and figures |
| `tests/` | Local correctness-contract and measurement checks |
| `sql/` and `config/` | Setup templates and placeholder connection configuration |
| `docs/` | Protocols, technical findings, reproduction instructions, and figures |
| `results/` | Run records, incremental journals, telemetry, and analysis |

The publication is a reviewed snapshot of the completed experiment. Measured source, frozen protocols, and the matched-suite evidence retain their original bytes. Private planning notes, editorial drafts, credentials, and local environments are outside this repository. Historical protocol statements about publication and budget describe the conditions when those protocols were declared.
