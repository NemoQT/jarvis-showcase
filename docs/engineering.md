# Engineering

Architecture, data pipeline, research methodology, testing and the incident journal of JARVIS as of 2 December 2026. Every figure comes from the private read-only audit of that date. Module names, parameters, thresholds and strategy details are deliberately left out.

- [Architecture](#architecture)
- [Data pipeline](#data-pipeline)
- [Research methodology](#research-methodology)
- [Testing and validation](#testing-and-validation)
- [What the incident journal taught](#what-the-incident-journal-taught)

## Architecture

![JARVIS system architecture](../assets/diagrams/system-architecture.svg)

The owner-side `jarvis/` package had 109 Python modules and 28,884 lines on 2 December 2026:

| Area | Modules | Lines | Responsibility |
|---|---:|---:|---|
| Research and backtesting | 31 | 7,338 | Hypothesis generation, development and evaluation splits, FDR control, confirmatory protocol, nightly pipeline, research worker |
| Broker adapters and order execution | 10 | 3,868 | Sandbox adapters, order lifecycle, partial fills, reconciliation, sanitized exports |
| Dashboards | 11 | 3,832 | Local operator, research and evidence views |
| Engine, supervision, operations, deploy | 14 | 3,473 | Main loop, watchdogs, interruption detection, database layer, scheduling, deploy and rollback |
| Reporting, analytics, memory | 12 | 2,795 | Scheduled reports, separated ledgers, sanitized summaries, a local notes mirror |
| Assistant, voice, AI reviewer | 10 | 2,129 | Read-only assistant, local voice, an offline-only reviewer bridge |
| Broker verification and probes | 8 | 2,052 | Approval-gated round-trip, cancel and stop tests; read-only probes |
| Risk, gates, controls, rate limiting | 6 | 1,206 | Risk controller, portfolio risk, readiness gate, fail-closed control state, rate gate |
| Remote bridge | 1 | 920 | Outbound-only, signed link for start and stop commands |
| Market data and indicators | 4 | 815 | Live quotes with freshness checks, indicators, option pricing |
| Shadow execution | 2 | 456 | Forward ledger filled at live broker quotes |

**Runtime.** A Windows scheduled task starts a supervisor at boot and at logon. The supervisor runs the engine, the dashboards, a research worker and the remote bridge, with heartbeat watchdogs and a crash-loop guard. The engine starts the nightly research pipeline after the market closes. Reports run at fixed Eastern times: pre-market, mid-session, end of session, weekly and monthly. A sanitized evidence summary syncs hourly to a private branch.

**Storage and interfaces.**
- Storage is one SQLite database in write-ahead-logging mode with explicit transactions, plus append-only journals.
- Dashboards (Streamlit) bind to the loopback address only, with usage statistics off.
- Main libraries: pandas, numpy, scipy, Streamlit, Plotly and Webull's SDK. Local speech models are faster-whisper, openWakeWord and Piper.

**Upstream boundary.** Only one broker-adapter module imports Webull's SDK and open-source skill. Everything else talks to that adapter.

**Timeline note.** The code was written from 19 November 2026 but first committed on 25 November 2026, so the git history understates the timeline.

## Data pipeline

1. **Sources.**
   - Live operation uses sandbox quotes and bars from the broker.
   - Research uses public historical data: daily and one-minute US equity bars back to 2016, macroeconomic series, and daily crypto prices.
   - Option trade bars are harvested for later study.
2. **Rate gate.** Every broker data call passes a client-side rate gate. Since 1 December 2026, one budget has been shared across processes. Protective exits are exempt from cooldowns.
3. **Cache and quality checks.** Every research bar goes through one central cache and its quality checks. Live quotes are checked for freshness before use.
4. **Timing.** The daily session planner runs only after the day's bar exists. It retries every 30 minutes until the bar is published.
5. **Evidence.**
   - Shadow trades are filled at live broker quotes with modeled slippage and fees.
   - Sandbox orders are recorded as intents before submission, keyed by a client order ID.
   - Only fills the broker confirms are booked, and only settled cash is used.
   - Each kind of evidence goes to its own ledger.
6. **Reporting.** Reports use a versioned schema. Secrets and sensitive fields are redacted before anything is written or synced.

## Research methodology

**The problem.** Test enough ideas and some will look good by chance. Suppose each of the 56,309 hypotheses were pure noise and judged with a plain 5 % significance filter. About 2,800 would still pass. A search with no correction will always find "winners".

**The pipeline.**
1. Each hypothesis is tested on a frozen *development* window first.
2. Benjamini-Hochberg false-discovery-rate (FDR) control is applied across every test the search has run, not just the latest batch.
3. Survivors get a single look at an untouched *evaluation* window.
4. Results are compared with random-entry benchmarks. An idea has to beat chance timing, not just zero.
5. The FDR computation is cross-checked independently against a reference statistics library.

**A structural review of the search itself** covered three things:
- statistical power: could the search detect an edge of realistic size?
- contamination of results by plain market exposure (beta);
- duplicate hypotheses that inflate the test count.

The power analysis showed the search could not reliably detect realistic edges. A clean "nothing found" from this search therefore means *not detected*. It does not mean *proven absent*.

**Confirmation versus robustness.** Passing a statistical test is necessary, but it is not enough. The confirmatory protocol has four parts:
- it is registered before any data is touched;
- it uses a beta-adjusted null hypothesis;
- it uses block-bootstrap resampling and a Holm correction;
- it allows exactly one look, recorded in an append-only registry.

By 2 December 2026 one candidate had passed this protocol formally. Additional robustness controls then showed that its "edge" was the selected stocks' own drift. It was rejected as not credible, and the protocol was upgraded to a second version. A separate frozen portfolio study told the same story. Its in-sample advantage disappeared on the untouched evaluation window and trailed an exposure-matched passive benchmark.

**Why "no edge" is a valid result.** The goal is to find out whether an edge exists without fooling yourself. A search that rejects its own best candidate, and says so in public, is doing that job. Running 56,309 tests is not success. On 2 December 2026 the funnel stood at 0 promoted and 0 qualified, and the project's own conclusion was "no demonstrated edge". The FDR part is reproduced on synthetic noise in [`fdr.py`](../examples/safety-patterns/safety_patterns/fdr.py).

## Testing and validation

**Inventory (2 December 2026).**

| | Test modules | Test functions |
|---|---:|---:|
| Owner tests (9,098 lines) | 44 | 531 |
| Webull's upstream tests | 17 | 236 |

Twenty `parametrize` decorators in the owner tests expand the count at run time.

**Recorded full-suite results.** These were self-recorded on one Windows PC. They are not CI results and were not re-run by the audit. They include Webull's upstream tests.

| Date | Result |
|---|---|
| 27 Nov 2026 | 754 passed |
| 28 Nov 2026 | 782 passed, 0 failed; then 795 passed |
| 1 Dec 2026 | 808 passed, 0 failed |
| 2 Dec 2026 | 838, 862, 884, 891 and finally 909 passed, 0 failed, one run per staging commit (the last on a clean tree) |

**Execution-path validation.**
- The offline validation of the execution path is pinned to a hash of its source files. Any edit invalidates it until the validation runs again.
- From 19 November to 1 December 2026, 13 of these validations ran, and all passed.
- On 2 December 2026 the execution-path test scope (12 modules) recorded 174 passed and 0 failed.

**Failure handling.**
- A test hook files a report for every failing test. Staging produced 15 such reports on 2 December 2026.
- One failure was a flaky test: a floating-point rounding of an incident's age to 0.0 in about 5 % of runs. It was root-caused and covered by a deterministic regression test.

**Broker verification tests** run against the sandbox and need a one-time approval code each. Four infrastructure tests were recorded as they happened:
- one passed;
- one cancel was verified;
- one cancel probe failed;
- one aborted at preflight because it was too close to the market open or close.

A broker-side stop verification failed on 2 December 2026. The stop-trigger test is still pending. A supervised nine-step verification of a second broker's paper API passed in staging on 2 December 2026.

**Audits.**
- A 48-hour full-system audit on 28 November 2026 produced a PASS/FIXED verdict table.
- Post-session audits report PASS, FAIL and NOT VERIFIED counts. For 1 December 2026 the counts were 11 PASS, 1 FAIL and 3 NOT VERIFIED.
- Atomic database writes are tested by crash injection.

**Gaps.** There is no CI, no coverage report and no dependency manifest for the JARVIS package. This showcase's own example tests do run in CI ([workflow](../.github/workflows/ci.yml)).

## What the incident journal taught

The append-only incident journal held 536 entries from 19 November to 2 December 2026: 368 WARN, 135 ERROR and 33 RISK.

| Category | What happened | Handling | Lesson |
|---|---|---|---|
| Broker or internet outage | 131 connection errors on 20 Nov; one broker outage of about 9.5 hours | Exponential backoff, new entries blocked, interruption recorded | Treat an outage as a state, not as an error to retry blindly |
| API rate limiting (HTTP 429) | Storms on 27 Nov and 30 Nov to 1 Dec | Fixed in stages: per-budget rate gate, patient batch mode for research, refetch of stale symbols only, cooldown exemption for protective exits, then one budget shared across processes (1 Dec) | Separate processes share one external limit, so budget it once |
| Engine down or PC sleep | 7 recorded interruptions | Supervisor restart, interruption log, reconciliation on start | Restart into STOPPED and reconcile before trusting local state |
| Data timing | The daily bar was not yet published at planning time (24 Nov) | The planner now waits until the bar exists | Check that input data exists instead of assuming a schedule |
| Broker order edge cases | 4 refusals to cancel an order still pending submission | Logged and retried | Brokers have intermediate states that local code must model |
| Verification tests | Preflight aborts, a revoked approval, a failed cancel probe, a failed stop verification | Fail closed; recorded as failures | A failed test is evidence, so record it rather than retry it away |
| Gate refusals | 3 refused attempts to enable validated paper trading (23 Nov twice, 26 Nov) | Gates worked as designed | Refusals belong in the log alongside successes |
| Loss circuit breakers | Daily and weekly limits reached in the sandbox on 2 Dec | New entries blocked, exits allowed | Protective exits must never be caught by entry limits |
| Evidence sync | 9 failed hourly pushes | Retried on the next run | Non-critical paths may retry; critical paths must fail closed |

Most quote and fill warnings (shadow, quotes, reconciliation) were knock-on effects of outages and rate limits, and were retried.
