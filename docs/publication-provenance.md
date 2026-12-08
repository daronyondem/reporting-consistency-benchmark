# Publication provenance

Published source and evidence were captured on September 29, 2026 from the completed experiment. This repository publishes a reviewed snapshot rather than the working repository's internal commit log.

## What is preserved

- All four matched-suite implementations, the earlier coordinated benchmark, the original pilot, their validators, and local tests.
- All twelve matched-suite run records and incremental journals, all six coordinated-benchmark run records and incremental journals, and both server telemetry captures — **100% byte-identical** to original cloud capture.
- Earlier results and controls, including measurements and cost-model scenarios that favor ClickHouse.
- The locked Python 3.12 dependency graph (`uv.lock`), deterministic dataset/SQLite oracle generator (`scripts/territory_data.py`), and metric calculators (`scripts/consistency_metrics.py`), unchanged from measurement time.

The [publication manifest](publication-manifest.json) lists both the original `source_sha256` and the current `published_sha256` for every exported file, with an explicit note for each post-measurement publication edit. The [matched-suite validation record](../results/consistency-suite/local-validation-v1.json) maps the original `recorded_measurement_sha256` values embedded inside all twelve run JSONs alongside current `published_sha256` digests. Both files are verified automatically by `tests/test_provenance.py` and `.github/workflows/ci.yml`.

Git identifiers recorded in the raw evidence, such as `386d6f8`, identify commits in the original local experiment repository. They are historical provenance, not commits that resolve in this public repository; per-file SHA-256 hashes provide exact content verification. Publication does not independently timestamp or certify the original protocol declaration.

## Disclosed publication edits

1. **Path and credential-redaction hardening:** Two local absolute filesystem prefixes in `results/correctness/20260929T010101083935Z_snowflake.json` (`PUT` statements) were replaced with `<BENCHMARK_ROOT>`. Post-measurement hardening in `scripts/` also scrubs logged `PUT` paths automatically, expands `~` paths in `safe_error()`, handles source archives without `.git/`, and adds `--credentials` and `--help` CLI flags across runners and plotting scripts. No SQL queries, workload logic, or measured outcomes changed.
2. **Editorial and typography cleanup:** Internal working-note phrasing, chat-screenshot filenames in non-benchmark setup metadata (`results/setup/*_console.json`, `*_account_configuration.json`, `public-list-price-research-20260929.json`), raw Python `repr()` formatting in generated report text, and missing-space typos in protocol prose were cleaned up. Technical claims, formulas, and limitations are unchanged.
3. **Reproduction guides and figure embeds:** Reproduction guides include the deterministic dataset-generation step on a fresh checkout, copy-paste telemetry/plotting commands, and clickable links; `README.md` and `docs/article.md` display editorial graphics (`docs/figures/reporting-consistency-overview.jpg` and `docs/figures/reporting-consistency-architecture.jpg`) while retaining the Matplotlib-rendered `.svg` files (`docs/figures/*.svg`) in the repository as the programmatic source of truth.
4. **Open-source release metadata:** `README.md`, `docs/article.md`, `LICENSE` (Apache-2.0), `LICENSE-DOCS` (CC-BY-4.0), `CITATION.cff`, `CONTRIBUTING.md`, `SECURITY.md`, `tests/test_provenance.py`, and `.github/workflows/ci.yml` were added for public release.

There are **no publication edits** to any of the twelve matched-suite run records (`.json` and `.jsonl`), the six coordinated-benchmark run records (`.json` and `.jsonl`), or the post-matrix Snowflake and ClickHouse telemetry captures.

## Recompute the findings

Follow the [matched-suite reproduction guide](reproduce-consistency-suite.md) or [coordinated-benchmark reproduction guide](reproduce-publication-performance.md). Local analysis regenerates expected states from the deterministic seed and checks response hashes, run summaries, matched request parameters, and consistency of the recorded source/protocol hashes across runs. Server reconciliation matches all recorded timed SQL IDs against the preserved server query logs.

Note on regenerated file hashes:
- Re-running `scripts/analyze_consistency_suite.py` or `scripts/analyze_publication_performance.py` updates `generated_at_utc` in `results/*/analysis-v1.json` while producing identical metrics and Markdown reports (once the corresponding `analyze_*_telemetry.py` step appends the server reconciliation section).
- Re-running `scripts/plot_*.py` updates embedded render timestamps (`<dc:date>`) in `docs/figures/*.svg`, PNG metadata, and Python version strings in `results/*/plot-environment.json`. Compare measured values or restore committed artifacts with `git checkout -- results/ docs/figures/` after local inspection.
