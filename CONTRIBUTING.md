# Contributing and Reproducing Results

Thank you for inspecting or reproducing this benchmark.

## Archival evidence vs. software improvements

- **Frozen archival artifacts:** Files under `results/` and historical protocol definitions (`docs/*-protocol-v1.md`, `docs/scenario-spec-v1.md`) document the September 29, 2026 benchmark run. Raw run records and server telemetry captures are retained byte-identically for auditability (`docs/publication-manifest.json`). Pull requests should not alter or overwrite preserved measurement records.
- **External reproductions:** If you run the benchmark on different hardware, regions, service tiers, or alternative data-model designs (for example, consolidated single-table ClickHouse block insertion or cached version metadata), open an issue or discussion linking your configuration, raw run artifacts, and findings rather than overwriting `results/`.
- **Harness and analysis fixes:** Bug reports or pull requests for `scripts/`, `tests/`, or documentation clarity are welcome. Run the offline verification suite before submitting changes:

```sh
uv sync --locked
uv run --locked python scripts/territory_data.py --output data/territory_1m_v1
uv run --locked python -m unittest discover -s tests -v
```

If a change modifies any file tracked in `docs/publication-manifest.json`, update its `published_sha256` and `publication_edits` entry so provenance tests remain green.

## Licensing

Contributions to code, SQL, and configuration are licensed under Apache-2.0 (`LICENSE`), and contributions to documentation or figures are licensed under CC-BY-4.0 (`LICENSE-DOCS`).
