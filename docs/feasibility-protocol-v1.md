# Fixed-rate feasibility protocol v1

Recorded before execution. Purpose: validate the client scheduler and observe update visibility
under light, steady reads. These are preliminary measurements on the existing 1M-row dataset;
one short trial per platform does not support a platform winner, production sizing, or tail-SLA claim.

| Parameter | Fixed setting |
|---|---|
| Mapping change | 10,000 of 100,000 customers (10% manifest); fixed sales |
| Duration | 60 seconds of scheduled arrivals |
| Baseline / change | 20 seconds baseline; change submitted at the 20-second slot |
| Offered traffic | 2 queries/second, 120 scheduled queries per platform |
| Query mix | Equal thirds: all-territory totals, portfolio ranking, customer detail |
| Parameters | Rotate the predeclared cases in the dataset manifest |
| Client concurrency | Four independent read connections, one separate change connection |
| Client queue | None; dropped request recorded if all readers are busy |
| Late scheduler slot | Drop if scheduling is more than 250 ms late; no catch-up burst |
| Diagnostic targets | 2-second response; two current primary reports observed within 30 seconds of change submission |
| Primary report | All-territory totals, every 1.5 seconds |
| Result cache | Disabled on both platforms; warmed data and reused client connections |
| Repetitions | One feasibility run each, Snowflake then ClickHouse; order bias remains a limitation |

Reset original mappings and verify all reference reports before each run. Warm each read
connection with the primary report outside the timed window. Record reset/warmup costs.
The changed state is checked across all reference cases after the timed window, then mappings
are restored again. Snowflake standard compute is suspended after all connections finish.

Record each offered slot, scheduling delay, actual start, completion, result hash/classification,
server query ID, errors, and drops. Client-visible response ends after transfer/parsing and
integer normalization; validation hashes are computed afterward. Also report time from the
scheduled slot, so dispatch delay is not hidden. Record process CPU time during the window.

Classify answers as old, new, invariant (both reference states identical), or other. An invariant
answer cannot establish freshness. Other/mixed results during in-flight changes are retained;
whether they violate a customer contract requires an explicit consistency/freshness promise.
The primary convergence bound uses completion of two consecutive new primary reports ordered
by their start times, and retains later observed regressions. This is an upper observational
bound with 1.5-second sampling, not an exact commit/visibility latency.

Summaries use nearest-rank empirical percentiles and show sample counts. Small per-family
samples and one trial are not adequate for stable production p95/p99 estimates. We will not
report p99 from this feasibility run. Failure counts and drops stay in the offered-load denominator.

Cloud timeouts, monitor, and trial constraints from [pilot protocol v1](scenario-spec-v1.md)
remain active. No configuration is tuned after seeing one platform's result within this pair.
Subsequent scale/tuning/repetition decisions must be documented separately.
