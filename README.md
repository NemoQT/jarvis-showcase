# JARVIS showcase

A personal market-research system that is **paper-only by construction**, written up as a software-engineering and quantitative-research case study. Its documented result is **no demonstrated edge**.

> **Status as of 2 December 2026**
> - Research and forward-shadow simulation have run on one Windows PC since 19 November 2026, and only while that PC is on.
> - Paper-only: orders can reach only a broker sandbox that uses test funds. No live-trading code path exists.
> - Result: no demonstrated edge. 56,309 strategy hypotheses have been tested and none has qualified.
> - Not a product or a service. This repository contains none of the JARVIS code.

**Not investment advice.** Nothing here claims performance or profitability. The examples in this repository use synthetic data and an in-memory fake broker, and they cannot trade.

## In one minute

JARVIS is a private system I designed to test trading ideas without risking money. It collects historical and current market data, tests large numbers of ideas under strict statistical rules, and simulates trades at live prices. It can also practice placing orders in a broker's sandbox, which uses test funds. It cannot trade real money: that capability is not in the code, and a guard blocks any request to a non-sandbox server.

Between 20 November and 2 December 2026 the system tested 56,309 ideas, and none met the bar. One idea passed a formal confirmation test. It was then rejected when further checks showed that its apparent advantage came from the selected stocks' own drift. The project's own conclusion is "no demonstrated edge". This repository shows how the system keeps a person in control, how it was tested, and what went wrong in its first two weeks.

## My role, AI use and provenance

- **My role.** I designed and directed the system: architecture, requirements, safety policy, review and approvals.
- **AI-assisted development.** Claude Code, an AI coding assistant, implemented most of the code and documentation under written rules I set. All 43 commits on my side of the private repository carry a Claude co-author trailer. The rules: sandbox only; never submit or approve orders; never read the secrets file; never change risk limits or switches; re-validate after any edit to execution code.
- **AI at runtime.** No AI is used in any trading or decision path. The operator assistant is read-only and routes requests with fixed patterns. A research-only reviewer that uses the OpenAI API was built and tested offline, with budget caps, a strict output schema and a kill file. It has never been switched on.
- **Provenance.** JARVIS is built on a private fork of Webull's open-source project [webull-inc/webull-openapi-skills](https://github.com/webull-inc/webull-openapi-skills) (Apache-2.0).
  - Webull's files are theirs and are not part of this showcase. I left them unchanged apart from a one-line fix to a Windows path assertion in one upstream test.
  - My part is the separate `jarvis/` package with its tests, scripts and documentation. A single broker-adapter module is the only code that uses Webull's skill and SDK.
  - Webull has not reviewed or endorsed this project.

## How it is built

![JARVIS system architecture: data, research and evidence, sandbox-only execution, and a control band across all three](assets/diagrams/system-architecture.svg)

As of 2 December 2026 the system was about 28,900 lines of Python in 109 modules, with 44 test modules containing 531 test functions. A supervisor started at boot runs four parts:
- the trading engine;
- local dashboards;
- a research worker;
- an outbound-only remote bridge.

State lives in one SQLite database with transactions, plus append-only journals. Size is not quality. Details are in [docs/engineering.md](docs/engineering.md).

## What is verified

Every claim about JARVIS in this repository comes from a read-only audit of the private repository, its database and its journals, made on 2 December 2026. The audit itself stays private because it references account data. Evidence labels:
- **Implementation**: confirmed by reading the code.
- **Recorded tests**: results the system recorded itself. These are not CI results.
- **Historical**: confirmed from the database, journals or dated evidence notes.
- **In development**: built but not in use.
- **Planned**: not built.

| Capability | Evidence | As of | Limits |
|---|---|---|---|
| Paper-only: a process-wide host allow-list on all broker SDK traffic, refusal to start outside the sandbox environment, no live-trading code path | Implementation | 2 Dec 2026 | Software controls on one PC; not externally audited |
| Operator controls: PIN-gated start, resume and reset; emergency stop without a PIN; persistent lock and kill file; risk edits that can only tighten | Implementation, Historical | 19 to 26 Nov 2026 | One operator |
| Nine-requirement readiness gate, including hash-pinned validation of execution code that any edit invalidates | Implementation, Historical | 19 Nov to 2 Dec 2026 | Validated track never enabled, because no strategy qualified |
| Orders recorded as intents before submission; unknown orders reconciled, never resent; only broker-confirmed fills booked; separate ledgers for backtest, shadow and paper results | Implementation | 2 Dec 2026 | Sandbox fills differ from live fills |
| Research with Benjamini-Hochberg FDR control across every test, frozen development and untouched evaluation windows, random-entry benchmarks, and an independent FDR cross-check | Implementation, Historical | 20 Nov to 2 Dec 2026 | Nothing has qualified |
| Full test suite: 909 passed, 0 failed (includes Webull's upstream tests) | Recorded tests | 2 Dec 2026 | Self-recorded on one PC; no CI; not re-run by the audit |
| Broker-sandbox verification tests with one-time approval codes; failures recorded as failures | Historical | 19 Nov to 2 Dec 2026 | Stop-trigger test still pending |
| Supervisor watchdogs and crash-loop guard; shared rate-limit budget with an exemption for protective exits; atomic database writes tested by crash injection | Implementation, Historical | 28 Nov to 2 Dec 2026 | One PC; rate-limit storms recurred until the 1 Dec fix |
| Outbound-only remote control: signed, expiring, replay-protected commands limited to start, stop and emergency stop | Implementation | 27 Nov 2026 | Production stop-then-start test pending |
| Staging and production split: test-gated, fast-forward-only deploys with automatic rollback and a market-hours freeze | In development | 2 Dec 2026 | Introduced that day; no production deploy yet |
| Research-only reviewer using the OpenAI API | In development | 25 Nov 2026 | Built and tested offline; never switched on |
| Options, futures and crypto execution after supervised verification | Planned | 2 Dec 2026 | Simulation adapters only; execution disabled in code |

## Results

- **Search.** 56,309 hypotheses were tested between 20 November and 2 December 2026, with false-discovery-rate control across every test. None was promoted and none qualified. A power analysis found that the search could not have detected edges of a realistic size. So the honest statement is "none found", not "none exists".
- **Confirmation.** One candidate passed a pre-registered confirmation test on held-out data. Robustness controls then showed that the apparent edge was the selected stocks' own drift, so the candidate was rejected and the protocol was upgraded.
- **Portfolio study.** An in-sample advantage disappeared on the untouched evaluation window and trailed an exposure-matched passive benchmark.
- **Forward and sandbox samples.** These are too small to mean anything, so no figures are published.

A search that rejects its own best candidate is the method working. [docs/engineering.md](docs/engineering.md#research-methodology) explains why "no edge" is a valid result.

## Limitations

- It runs on one personal Windows PC and only while that PC is on. It has two weeks of operating history and one operator.
- The test results are self-recorded. There is no CI, no coverage report and no dependency manifest for the JARVIS package.
- The controls are software only and have not been externally audited. Sandbox fills are not live fills.
- Not production-grade. Production ran behind staging on 2 December 2026, and the new deploy tool had not yet been used.

## Synthetic demonstration

[examples/safety-patterns](examples/safety-patterns/README.md) holds original, standard-library-only Python. It is not JARVIS code. It demonstrates seven patterns:
- a sandbox-only host guard;
- an order state machine that reconciles instead of resending;
- risk limits that can only tighten;
- a controller that defaults to stopped;
- readiness checks;
- evidence ledgers that refuse to mix;
- Benjamini-Hochberg control on pure noise.

It has 90 tests, which run in CI on Python 3.11 and 3.12. One test proves that no network module is imported or used.

```
cd examples/safety-patterns
python demo.py
python -m unittest
```

## Privacy and security

This repository withholds the following:
- the private code and its history;
- account data, balances and any profit or loss figures;
- strategy details and risk-limit values;
- broker hosts, keys and private URLs.

To report a problem, see [SECURITY.md](SECURITY.md).

## Read more

- [docs/engineering.md](docs/engineering.md): architecture, data pipeline, research methodology, testing and the incident journal
- [docs/safety-and-status.md](docs/safety-and-status.md): environments, safety gates, human oversight, dated status and limitations
- [examples/safety-patterns/README.md](examples/safety-patterns/README.md): the runnable synthetic demonstration

## License and contact

The original code and documentation in this repository are released under the [MIT License](LICENSE). The license does not cover the private JARVIS code or Webull's project.

Diego Jimenez Hueso, Founder, NEMO Growth LLC. Central New Jersey, USA. [hello@nemogrowth.com](mailto:hello@nemogrowth.com) · [nemogrowth.com](https://nemogrowth.com)
