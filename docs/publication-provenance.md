# Publication provenance

Published source and evidence were prepared on September 29, 2026 from the completed local experiment. This repository starts with a reviewed snapshot; it does not publish the private working repository's Git history.

## What is preserved

- All four matched-suite implementations, the earlier coordinated benchmark, the original pilot, their validators, and local tests.
- All twelve matched-suite run records and incremental journals, both matched-suite telemetry captures, and the existing analysis.
- Earlier results and controls, including measurements that favor ClickHouse.
- The measured source modules, frozen protocol files, and dependency lock, unchanged from the local source snapshot.

The [publication manifest](publication-manifest.json) lists source and published SHA-256 hashes for every exported file, with an explanation for each publication edit. The [original validation record](../results/consistency-suite/local-validation-v1.json) lists the frozen matched-suite module, protocol, and lock hashes. These hashes can be checked against the files in this repository.

Git identifiers recorded in the raw evidence, such as `386d6f8`, identify commits in the original local experiment repository. They are historical provenance, not commits that can be resolved in this public repository. The recorded per-file hashes provide the comparison with published source. Publication does not independently timestamp or certify the original protocol declaration.

## Disclosed publication edits

1. Two local absolute filesystem prefixes in the initial Snowflake correctness log's `PUT` statements were replaced with `<BENCHMARK_ROOT>`. This affects only `results/correctness/20260929T010101083935Z_snowflake.json`; measurements, SQL operations, and outcomes are unchanged.
2. Recruiting-oriented wording was removed from two sentences/headings in the capability findings. Its technical claims, evidence, and limitations are unchanged.
3. The reproduction guides now include the deterministic dataset-generation step for a fresh checkout and commands for the published figure renderers. The private editorial draft generator is omitted.
4. A public README and this provenance document were added. Private planning logs and article drafts were not exported.

There are no publication edits to the matched-suite run records, telemetry captures, measured source, or frozen protocols. Original source hashes remain in the raw records; the manifest discloses the different hash for the one path-redacted setup log.

## Recompute the findings

Follow the [matched-suite reproduction guide](reproduce-consistency-suite.md). Local analysis regenerates expected states and checks response hashes, run summaries, matched request parameters, and consistency of the recorded source/protocol hashes across runs. Server reconciliation matches the recorded timed SQL calls to the preserved telemetry.

The historical analysis timestamps change when reports are regenerated. Preserve the committed input files and compare measured fields rather than treating a new analysis timestamp as a new cloud experiment.
