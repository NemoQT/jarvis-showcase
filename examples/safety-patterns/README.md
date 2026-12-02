# Safety patterns (synthetic demonstration)

Original, from-scratch Python that demonstrates seven generic safety patterns for automated market-research software. It is **not** code from JARVIS. It contains no trading strategy and no real settings, and it **cannot trade**. The "broker" is an in-memory Python object, the prices are seeded random noise, and a test proves that no network module is imported or used.

Requires Python 3.10 or later and nothing else (standard library only).

## Run it

From this folder:

```
python demo.py              # readable walkthrough of all seven patterns
python analytics_demo.py    # descriptive statistics on three synthetic ledgers
python -m unittest          # 90 tests
```

## What each pattern does

| # | Module | Pattern | What the tests prove |
|---|---|---|---|
| 1 | `host_guard.py` | Sandbox-only host guard | A non-allow-listed host is refused before the transport is called. Look-alike hosts, `user@host` tricks and plain HTTP are refused. The broker client will not build on an unguarded transport. |
| 2 | `orders.py` | Order state machine | Each order is recorded as an intent before it is sent and submitted at most once. A lost reply makes it UNKNOWN, and a resend is refused. Reconciliation adopts the broker's own record. Randomized sequences against a misbehaving fake broker never break an invariant. |
| 3 | `risk_limits.py` | Limits that can only tighten | Every violated limit is reported. Loosening is refused and logged, and so is a mixed change. Loss breakers block new entries but never block an exit. |
| 4 | `run_control.py` | Stop/lock controller | A missing or corrupt state file means STOPPED. The emergency lock is written first and survives a restart. An external kill file takes effect at the next check. A reset needs the phrase plus flat and reconciled positions, and it never restarts anything. |
| 5 | `readiness.py` | Readiness-check registry | Every check must pass, and a crashing check or an empty registry fails. A source-hash pin is invalidated by any edit to the pinned files. |
| 6 | `ledgers.py` | Evidence ledgers | Backtest, shadow and paper trades cannot be recorded into, merged with or summed across another kind of ledger. |
| 7 | `fdr.py` | False-discovery-rate control | On pure noise, a plain 5 % filter "finds" winners and Benjamini-Hochberg finds none. A strong planted effect is still found. The tests include a known-answer check of the adjusted p-values. |

Supporting modules: `fake_broker.py` is a deterministic in-memory broker that can be scripted to reject, lose a request or lose a reply. `synthetic.py` generates seeded random-walk prices for invented symbols (`python -m safety_patterns.synthetic --days 5`).

## Limits of this demonstration

- All limits, quantities and prices are illustrative. They have no relation to JARVIS's settings.
- The FDR test statistic uses a normal approximation. Real research also has to deal with autocorrelation, overlapping holding periods and dependence between strategies.
- These patterns reduce specific risks. They do not make a system safe on their own.
