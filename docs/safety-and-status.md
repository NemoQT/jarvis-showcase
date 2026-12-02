# Safety and status

How JARVIS keeps trading inside a broker sandbox, how a person stays in control, and where things stood on 2 December 2026. The mechanisms are described generically. Values such as limits, thresholds, time windows and hosts are deliberately left out.

- [Environments](#environments)
- [Why real-money trading is unreachable](#why-real-money-trading-is-unreachable)
- [Human oversight](#human-oversight)
- [A gate doing its job](#a-gate-doing-its-job)
- [Status on 2 December 2026](#status-on-2-december-2026)
- [Limitations and open items](#limitations-and-open-items)

## Environments

![Environments and safety gates](../assets/diagrams/environments-and-safety-gates.svg)

| Environment | Status on 2 Dec 2026 | Notes |
|---|---|---|
| Backtest and research | Running while the PC is on | 56,309 hypotheses tested since 20 Nov 2026; none qualified |
| Forward shadow | Running | Simulated fills at live broker quotes; no broker orders |
| Sandbox paper, experimental | Active | The owner switched it on with a PIN on 26 Nov 2026, and the first sandbox orders were placed on 27 Nov 2026. It trades unvalidated strategies under tighter limits, and its results are never used as qualification evidence. |
| Sandbox paper, validated | Never enabled | Three enable attempts were refused by the gates (23 Nov twice, 26 Nov). No strategy has qualified. |
| Second broker, paper API | Staging only | The supervised nine-step verification passed on 2 Dec 2026. The routing switch is built but does not run in production. |
| Options, futures, crypto execution | Disabled in code | Simulation adapters only. Order submission raises an error. |
| Real money | Does not exist | No code path. See the next section. |

Backtest, shadow, experimental paper and validated paper results are kept in separate ledgers and labeled. They are never combined into one figure.

## Why real-money trading is unreachable

- **Transport guard.**
  - The broker SDK's HTTP layer is patched process-wide with a guard.
  - The guard allows only the broker's sandbox hosts. A request to any other host raises a safety error before any byte leaves the process.
- **Start-up refusal.**
  - The broker adapter refuses to start unless the configured environment is the sandbox and the region is the expected one.
  - It also refuses if the guard is not installed.
  - The account identifier is held in memory only.
- **Second adapter.** The second broker adapter (staging only) has its own guards:
  - it is pinned to the paper host and the data host;
  - it refuses keys that are not paper keys;
  - order placement is off by default;
  - no shorting: every sale must be covered by a holding;
  - no margin: every purchase must fit within settled cash;
  - extended-hours trading is always off;
  - the routing layer refuses any account that is not cash-only.
- **Read-only probe.** A separate probe can only issue read requests.
- **Code search.** A search of the package found no non-sandbox broker host.
- **Remote status.** The status sent to the remote view states that real-money execution is disabled and does not exist.

The synthetic demonstration reproduces the guard pattern in [`host_guard.py`](../examples/safety-patterns/safety_patterns/host_guard.py), including a test that nothing reaches the transport when a host is refused.

## Human oversight

| Control | Behavior | Example in this repo |
|---|---|---|
| Operator PIN | Stored as a salted, iterated hash. An entered PIN stays valid only briefly, and repeated failures lock it out. It is required to start, resume, stop and close, reset, enable paper trading or edit risk settings. | None |
| Emergency stop | Needs no PIN. It writes a persistent lock to the database and to a file, survives restarts, cancels orders and flattens positions, and reports success only when the broker confirms. A separate kill script writes a KILL file as a further stop. | [`run_control.py`](../examples/safety-patterns/safety_patterns/run_control.py) |
| Default to stopped | A missing control record means STOPPED, and the lock always wins. The journal shows this on 19 Nov 2026, when a restart came up STOPPED until START. | `run_control.py` |
| Reset | Needs the PIN and the typed word RESET. | `run_control.py` (adds flat-and-reconciled checks) |
| Risk settings | Edits can never exceed the originally approved values. Every change, accepted or refused, is logged, and some caps are hard-coded. Daily and weekly loss breakers block new entries. | [`risk_limits.py`](../examples/safety-patterns/safety_patterns/risk_limits.py) (stricter: no field may loosen at all) |
| Readiness gate | There are nine requirements, all of which must hold (listed after this table). | [`readiness.py`](../examples/safety-patterns/safety_patterns/readiness.py) |
| Experimental track | A separate owner switch with an explicit "UNVALIDATED" acknowledgment. It is refused unless the three infrastructure requirements pass, it runs under tighter limits, and its results never count as evidence. | [`ledgers.py`](../examples/safety-patterns/safety_patterns/ledgers.py) |
| Order handling | An intent is recorded before submission with its own client order ID. Unknown orders are reconciled, never resent, and only fills the broker confirms are booked. | [`orders.py`](../examples/safety-patterns/safety_patterns/orders.py) |
| Broker verification tests | Each test needs a single-use approval code. If a test order's state cannot be confirmed, the emergency lock engages. | None |
| Remote commands | Limited to start, stop, stop and close, and emergency stop. Commands are signed, expire quickly and are protected against replay. The bridge connects outbound only, and risk settings and switches cannot be changed remotely. | None |
| AI boundaries | The coding agent works under written rules: sandbox only, no orders, no secrets, no limit changes, re-validate execution code after edits. The offline reviewer cannot submit orders, change limits or add task types, and anything out of scope goes to the owner. | None |

The nine readiness requirements:
1. A broker round trip is verified.
2. The cancel path is verified.
3. An offline validation of the execution path is pinned to a hash of its source files.
4. There is historical evidence on a development window and an untouched evaluation window.
5. There is forward evidence over a minimum number of trades and days, with a bootstrap test.
6. The strategy is enabled.
7. The operator switch is on.
8. The engine is in paper mode and active.
9. There is no lock, the broker is reachable, positions are reconciled and no order is in an unknown state.

## A gate doing its job

On 2 December 2026 a file in the production checkout was edited. That changed the hash of the execution-path code, and the engine stopped opening new sandbox positions. Exits were unaffected. The gate did what it was built to do.

The fix was to the process, not to the gate. A staging and production split was introduced the same day:
- development happens in a separate worktree on a snapshot database;
- production changes only through a deploy tool that runs the tests first;
- deploys are fast-forward only, roll back automatically, and are frozen during market hours.

On 2 December 2026 the daily and weekly loss breakers also tripped in the sandbox, and new entries were blocked as designed.

## Status on 2 December 2026

- **Running:**
  - the research worker;
  - forward shadow;
  - the experimental sandbox-paper track, whose loss breakers were blocking new entries.
- **Deployment.** Production was 27 commits behind staging, and the new deploy tool had not yet been used.
- **Pending owner actions:**
  - the broker stop-trigger verification;
  - a stop-then-start test of the remote commands in production.
- **Drift.** The package's own header and readme still described an earlier version.
- **Planned, not built:** execution for options, futures and crypto after supervised verification.

This page is a dated snapshot. It is not updated automatically.

## Limitations and open items

- **Scale.** One personal Windows PC, running only while it is on. Two weeks of history and a single operator.
- **Assurance.**
  - The controls are software only and have not been externally audited.
  - A determined person with access to the PC could change the code. The hash-pinned gate makes such a change visible; it does not make it impossible.
- **Evidence.**
  - Sandbox fills are not live fills.
  - The forward samples are too small for any performance conclusion.
  - The research search was underpowered for realistic edges.
- **Engineering gaps.**
  - The test results are self-recorded.
  - There is no CI and no coverage report.
  - There is no dependency manifest for the JARVIS package.
