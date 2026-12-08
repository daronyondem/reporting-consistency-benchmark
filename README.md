# Snowflake and ClickHouse reporting-consistency benchmark

[![Offline Reproducibility CI](https://github.com/daronyondem/reporting-consistency-benchmark/actions/workflows/ci.yml/badge.svg)](https://github.com/daronyondem/reporting-consistency-benchmark/actions/workflows/ci.yml)
[![Code License: Apache-2.0](https://img.shields.io/badge/Code_License-Apache_2.0-blue.svg)](LICENSE)
[![Docs & Data License: CC BY 4.0](https://img.shields.io/badge/Docs_%26_Data-CC_BY_4.0-lightgrey.svg)](LICENSE-DOCS)

Companion code, protocols, and preserved evidence for **[Snowflake vs. ClickHouse: Keeping business reports consistent through failed updates](docs/article.md)**. The benchmark asks whether customer assignments and sales quotas remain consistent while reports continue through successful updates, a deliberately failed update, and a retry.

The matched suite compares four implementations on the same synthetic data and request schedule:

| Implementation | Failed-window wrong (`180–190 s`) | Whole-run wrong | SQL calls / report | Median response | p95 response |
|---|---:|---:|---:|---:|---:|
| Snowflake native transactions | **0 / 60 (0.0%)** | **0 / 1,800 (0.00%)** | 1 (`JOIN`) | **272.4 ms** | 464.4 ms |
| ClickHouse independent writes *(disqualified)* | **56 / 60 (93.3%)** | 64 / 1,800 (3.56%) | 1 | 180.9 ms | 201.2 ms |
| ClickHouse + DIY publication ledger | **0 / 60 (0.0%)** | **0 / 1,800 (0.00%)** | 2 (`+ledger`) | 292.0 ms *(+61.4%)* | **320.0 ms** |
| Snowflake independent-write control | 51 / 60 (85.0%) | 74 / 1,800 (4.11%) | 1 | 272.2 ms | 426.7 ms |

![When a two-table refresh fails: 93.3% wrong reports—or a +61.4% DIY coordination tax](docs/figures/reporting-consistency-overview.jpg)

*Three five-minute repetitions per configuration ([reproducible SVG source](docs/figures/consistency-story-v3.svg)).*

These are observations from three five-minute runs per configuration, with one deliberately failed two-table refresh per run (`180–190 s`). Averaging over five minutes dilutes that ten-second failure spike to `3.56%`, whereas **93.3% (`56 / 60`)** of uncoordinated ClickHouse reports during the failed-refresh window returned inconsistent numbers (and `85.0%` in the uncoordinated Snowflake control, confirming transactions—not engine arithmetic—prevent partial visibility). Timings include a macOS client in Washington, network round trips to AWS us-east-1, connectors, and query execution. Hardware equivalence is not asserted.

Snowflake's native transaction implementation kept reports consistent using an ordinary single-query `JOIN` with zero dead-row bloat. ClickHouse Cloud rejected `BEGIN TRANSACTION` (`Code 48: NOT_IMPLEMENTED`); matching `0` violations required an application-managed publication ledger, `2×` SQL calls per report (`3,600` vs. `1,800`), `+50%` customer-row growth in five minutes (`100k → 150k` rows, including `10k` dead rows from the failed batch), and a **+61.4% median latency increase** (`180.9 → 292.0 ms`). Against that coordinated ClickHouse path, Snowflake had the `6.7%` lower median (`272.4 ms`); ClickHouse had the lower `p95` (`320.0 ms` vs. `464.4 ms`) and faster sampled publication confirmation. One correct Snowflake report exceeded the two-second target (`2.077 s`). The experiment does not establish a universal speed or cost winner across all workloads.

![What it takes to guarantee 0% inconsistent reports](docs/figures/reporting-consistency-architecture.jpg)

*Architectural and measured 5-minute footprint comparison ([reproducible SVG source](docs/figures/consistency-architecture-v4.svg)).*

## Read the evidence

- [Full benchmark article](docs/article.md): narrative walkthrough of the business rule, architecture tradeoff, and measured outcomes.
- [Matched-suite results](docs/consistency-suite-results-v1.md): all twelve runs, error phases, per-run metrics, controls, and server reconciliation.
- [Frozen matched-suite protocol](docs/consistency-suite-protocol-v1.md): workload, failure schedule, definitions, and execution order.
- [Reproduce the matched suite](docs/reproduce-consistency-suite.md): local analysis and optional cloud execution.
- [Earlier coordinated benchmark](docs/coherent-report-performance-results-v1.md): six runs of the two coordinated designs, retained separately.
- [Atomic publication probe](docs/atomic-publication-findings-v1.md) and [initial pilot](docs/pilot-results-v1.md): earlier evidence, including results favoring ClickHouse.
- [Publication provenance](docs/publication-provenance.md): file hashes, historical source identifiers, and disclosed publication edits.
- [Primary sources consulted](docs/sources.md): vendor transaction, consistency, connector, and pricing documentation referenced during design.

## Run locally without cloud credentials

The runtime uses Python 3.12 and the dependency versions in `uv.lock`. Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then:

```sh
uv sync --locked
uv run --locked python scripts/territory_data.py --output data/territory_1m_v1
uv run --locked python -m unittest discover -s tests -v
uv run --locked python scripts/analyze_consistency_suite.py \
  --matrix results/consistency-suite/20260929T062909Z_matrix.json
uv run --locked python scripts/analyze_consistency_telemetry.py \
  results/consistency-suite/20260929T073254208192Z_snowflake_telemetry.json \
  results/consistency-suite/20260929T073254210510Z_clickhouse_telemetry.json
```

These commands generate the deterministic dataset and SQLite reference, run local contract and provenance tests, and re-verify preserved measurements. They do not contact either database. The analysis commands regenerate reports and analysis JSON files; `generated_at_utc` timestamps in `analysis-v1.json` update on regeneration. Run primary analysis before telemetry analysis to retain the report's appended reconciliation section.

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
| `tests/` | Local correctness-contract, measurement, and provenance checks |
| `sql/` and `config/` | Setup templates and example connection configuration |
| `docs/` | Protocols, technical findings, reproduction instructions, and figures |
| `results/` | Run records, incremental journals, telemetry, and analysis |

The publication is a reviewed snapshot of the completed experiment. All raw matched-suite and coordinated-benchmark run records and server telemetry captures retain their original bytes; disclosed post-measurement hardening and editorial updates are tracked in [publication-manifest.json](docs/publication-manifest.json). Credentials and local environments remain outside this repository. Historical protocol statements about trial budgets and execution bounds describe the conditions when those protocols were declared.

## How to cite

See [`CITATION.cff`](CITATION.cff) (or use GitHub's **Cite this repository** menu):

```bibtex
@misc{yondem2026reportingconsistency,
  author = {Yondem, Daron},
  title  = {Snowflake and ClickHouse Reporting-Consistency Benchmark},
  year   = {2026},
  url    = {https://github.com/daronyondem/reporting-consistency-benchmark}
}
```

## License

- **Code, SQL, and configuration (`scripts/`, `tests/`, `sql/`, `config/`, `pyproject.toml`):** Licensed under the [Apache License 2.0](LICENSE).
- **Documentation, figures, and benchmark evidence (`docs/`, `README.md`, `results/`):** Licensed under [Creative Commons Attribution 4.0 International (CC BY 4.0)](LICENSE-DOCS).
