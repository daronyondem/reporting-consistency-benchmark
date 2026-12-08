# Trial and cost ledger

Authorized out-of-pocket spend: **$0**. Trial credits are tracked independently by vendor.
No paid external runner is authorized. Unknown values remain unknown rather than zero.

> **Archival note:** Entries below are point-in-time operational logs recorded on September 29, 2026 during trial execution. Items marked *pending* or *unverified* reflect vendor billing/metering lag at capture time rather than unfinished benchmark work.

| Vendor | Allowance evidence | Pre-pilot console balance | Expiry | Paid billing status |
|---|---|---|---|---|
| Snowflake | Confirmed $400 of $400 remaining and Enterprise edition, Sep 29 UTC / Sep 28 Pacific | $400 displayed in console | Exact timestamp unknown | Not supplied |
| ClickHouse | Observed 300.00 remaining, Sep 29 UTC / Sep 28 Pacific | 300.00 credits displayed in console | Exact timestamp unknown | Not supplied |

## Activity charges

| Activity | Planned resource use | Observed charges | Status |
|---|---|---|---|
| Local tooling and docs | Existing Mac, package downloads | No vendor compute charge attributable to local installation | Setup |
| ClickHouse connection check | Client initialization plus two bounded SELECT queries; may resume service | Pending billing observation; not assumed zero | Completed; see setup JSON, September 29 00:01 UTC |
| Snowflake connection check | One failed login followed by a successful constant/context query | Pending billing observation; not assumed zero | Passed September 29 00:21 UTC; no warehouse explicitly selected or created |
| 1M-row correctness pilots | Existing standard XS and fixed ClickHouse service | Metering pending; not zero | Both passed; see results/correctness |

Record balance timestamps, service up/down times, per-resource rates and units, minimum
billing periods, and delayed adjustments for each batch. A vendor's accrued charges and
its list-price modeled workload cost are distinct measures and must be labeled separately.
Include setup/loading charges in the total trial budget even if excluded from a specifically
defined steady-state serving metric.

## Pilot allocation

Balances above are recorded as displayed and may lag accrued setup charges. A 20% planning
reserve corresponds to $80 of Snowflake trial balance and 60 ClickHouse credits. The prepared
Snowflake setup uses a shared 10-Snowflake-credit resource monitor for both warehouses;
10 credits is not $10 and is not a complete spending cap. The monitor was verified active with zero used credits before the first correctness load.
The first bounded pilot has now run; source-time displayed balances above predate that usage.
Current remaining balances and USD attribution await metering; no paid upgrades or external resources were used.

- 2026-09-29T00:44:57.574991+00:00: Anonymous-block format probes failed before execution because no warehouse was selected; metadata SHOW checks succeeded. No compute warehouse was resumed during the format check. The replacement admin setup block requires an existing warehouse and may incur setup compute/minimum billing; record its observed warehouse size, runtime, and usage after execution. Benchmark warehouses remain configured to be created initially suspended.

## First completed workload stages — September 28 Pacific / September 29 UTC

- Correctness: Snowflake 01:01:01–01:01:32 UTC; ClickHouse 01:01:54–01:02:24 UTC.
- Feasibility including setup/reset: Snowflake 01:07:23–01:08:48 UTC; ClickHouse 01:09:20–01:10:26 UTC.
- Snowflake monitor displayed 0.05 credits used / 9.95 remaining in its 10-credit quota
  before the final telemetry SELECTs. This is a source-time monitor reading, not dollars,
  not the trial balance, and subject to metering delay. Interactive remained suspended.
- Server-profile collection first failed on Snowflake with no warehouse (606), then ran
  on standard compute under the same <2-used-credit preflight guard. Both warehouses were
  verified suspended afterward at approximately 01:13:36 UTC. Count this additional
  warehouse activation and its minimum billing as experiment overhead.
- Hourly Snowflake warehouse metering returned no rows yet; do not treat missing rows as
  zero cost. Dollar rates, refreshed trial balances, and final attribution remain unresolved.
- ClickHouse server logs were collected at 01:12:25 UTC; that read may extend its 15-minute
  idle tail. All replicas, loading, resets, telemetry, and idle time belong in cost accounting.
- No external compute/storage account, subscription upgrade, or paid runner was created.

## Atomic publication probe — September 29 UTC

- Snowflake 01:35:56–01:36:41 UTC: reused standard XS, isolated dimensions, existing 1M facts read-only. Monitor showed 0.08 used credits before and 0.10 after; lag may apply. Both warehouses suspended in cleanup; Interactive unused. Count activation/minimum billing and retained transient-table storage. No dollar rate or current trial balance inferred.
- ClickHouse 01:37:07–01:37:38 UTC: existing fixed service; retained histories 160k customer rows, 400 quota rows and 4 commit markers. Capability-only retry 01:38:58–01:38:59 UTC may extend 15-minute idle tail. No resize, paid upgrade, or external resources. Include all replicas, storage, experiment overhead and idle tail in eventual cost accounting.

## Six-run coherent-report performance matrix — September 29 UTC

- Matrix envelope: 02:14:44–02:46:22 UTC, including preparation and alternating vendors. Each platform has exactly 900 declared warm-serving seconds and 1,800 qualifying reports. Resource windows and setup/validation durations are retained per run. Do not bill each nearly-300-second floating-point interval as a separate six-minute service session.
- The standard Snowflake warehouse monitor moved from 0.11 used credits before the matrix to 0.23, 0.36 and 0.49 after successive runs, then 0.51 after diagnostics. These are source-time readings of a shared 10-credit monitor, not dollars or remaining trial balance. Both warehouses were suspended at 02:46:57 UTC; Interactive remained unused.
- At 02:46:57 UTC, account-usage warehouse records totaled 0.455625 compute credits plus 0.048545257 cloud-services credits before applicable adjustment across the returned hours, including earlier experiment work. The current hour and diagnostic minimum can lag. Daily account records showed a different boundary/lag (September 29: 0.450750 billed credits with cloud-services adjustment). Neither is a final matrix-only invoice. Organization currency usage failed with object-unavailable-or-unauthorized error 2003; preserved in evidence.
- ClickHouse remains the same fixed two replicas, 16 GiB / 4 vCPU each. Last diagnostic request completed around 02:46:43 UTC and can extend its 15-minute idle tail. Actual invoice, current trial balance and plan-specific rate are unverified; no control-plane API key was available. No resize or paid upgrade occurred.
- Public model: Snowflake Enterprise AWS Gen2 XS consumes 1.35 credits/hour at $3/credit = $4.05/hour. ClickHouse's published Enterprise default-profile scenario is four 8 GiB compute units at $0.39030/unit-hour = $1.5612/hour. The account's ClickHouse plan is not asserted to be Enterprise. Historical-looking Basic/Scale entries in the current calculator bundle are preserved but not treated as verified current rates. See `results/publication-performance/public-list-price-research-20260929.json` and its primary source URLs.
- For 900 seconds allocated from continuously running warm capacity, compute-only cost is $1.0125 Snowflake and $0.3903 ClickHouse Enterprise scenario: $0.5625 and $0.2168 per 1,000 qualifying reports. This model favors ClickHouse; it is not total workload cost or account billing.
- Additional dimensions: setup/loading/warming, final validation, telemetry/minimum billing, alternating-platform idle gaps and idle tail, storage/backups, transfer, cloud-services adjustments and retained tables. Storage metadata snapshots exist, but average billed bytes/retention are not reconciled. These items are unpriced or partly metered rather than assumed zero. No engineering-hours or outage-dollar savings are assigned.
- Source-time console balances ($400 Snowflake and 300.00 ClickHouse credits at 00:31 UTC) predate this work. Existing trial services funded the bounded runs; no external paid resource, paid load generator or subscription change was created.


## Twelve-run matched error-rate suite — September 29 UTC

- Matrix envelope: **06:29:09–07:32:11 UTC**, twelve 300-second runs, 7,200 reports. Each platform has 1,800 declared warm-serving seconds across its two modes. The saved Gen2 rate implies 0.675 Snowflake compute credits for those measured windows alone; setup, warming, minimum billing and diagnostics are additional consumption.
- Existing trial services only. No resize, subscription upgrade, new external resource or paid runner. Snowflake's preflight monitor was **0.53 used credits** before the first run, **1.30** before final diagnostics and **1.32** at cleanup. This is a cumulative shared monitor reading, subject to lag, not dollars or a current trial balance. Every run stayed below the 2-used-credit preflight guard; the original 10-credit monitor was never reset.
- Both Snowflake warehouses were verified **SUSPENDED** in the final capture completed **07:33:13 UTC**. Interactive remained unused. The diagnostic activation is included in experiment overhead.
- Account warehouse metering returned three rows covering different hours, including earlier work and a partial current hour. Daily billed usage showed September 29 compute/billed credits **1.188374947**, with cloud-services credits **0.108838578** offset in that daily record. These differing boundaries and lag prevent treating the rows as a final suite-only bill. Information-schema hourly metering again returned no rows; organization currency usage failed with error **2003**. Missing/unavailable data is not zero cost.
- ClickHouse diagnostic capture completed **07:32:55 UTC**. Capacity remains two fixed 16 GiB / 4 vCPU replicas with configured 15-minute idling; no later SQL polling was performed. Idle state is not directly confirmed. Alternating-platform gaps and the final idle tail consume capacity beyond the measured request windows.
- New dimension/history tables and shared facts remain for audit: table-byte metadata is captured, but billed average storage, backups, transfer and retained-table costs are not fully reconciled. The older rate scenario remains separate from account-specific billing; no Snowflake cost win is inferred.
- Latest console-observed balances remain the pre-experiment $400 Snowflake and 300.00 ClickHouse credits. This entry records resource consumption without inventing refreshed balances. Raw captures and reconciliation: `results/consistency-suite/*_telemetry.json` and `telemetry-analysis-v1.json`.
