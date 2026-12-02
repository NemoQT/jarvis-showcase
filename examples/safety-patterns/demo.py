"""A readable walkthrough of the seven safety patterns.

Run from this folder:  python demo.py

Everything runs in memory on synthetic data. The "broker" is a Python
object; no network connection is opened and no real order can be placed.
All limits and quantities are illustrative.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from safety_patterns import fdr  # noqa: E402
from safety_patterns import synthetic as synthetic_prices  # noqa: E402
from safety_patterns.run_control import ControlError, Controller  # noqa: E402
from safety_patterns.fake_broker import (  # noqa: E402
    SANDBOX_HOST,
    BrokerClient,
    FakeBroker,
    InMemoryTransport,
    Outcome,
)
from safety_patterns.host_guard import HostGuard, SafetyViolation  # noqa: E402
from safety_patterns.ledgers import EvidenceKind, Ledger, MixedEvidenceError, TradeRecord  # noqa: E402
from safety_patterns.orders import IllegalTransition, OrderBook  # noqa: E402
from safety_patterns.readiness import CheckResult, ReadinessRegistry, SourceHashCheck  # noqa: E402
from safety_patterns.risk_limits import (  # noqa: E402
    LimitLooseningRefused,
    PortfolioView,
    ProposedOrder,
    RiskLimitChecker,
    RiskLimits,
)

LIVE_HOST = "live.fake-broker.test"  # stands in for a real-money endpoint; it is just another dict entry


def section(number: int, title: str) -> None:
    print()
    print(f"{number}. {title}")
    print("-" * (len(title) + 3))


def say(text: str) -> None:
    print("   " + text)


def demo_host_guard() -> tuple[OrderBook, FakeBroker]:
    section(1, "Sandbox-only host guard")
    network = InMemoryTransport()
    sandbox, live = FakeBroker(), FakeBroker()
    network.register(SANDBOX_HOST, sandbox)
    network.register(LIVE_HOST, live)  # reachable in principle, to show the guard matters
    guarded = HostGuard({SANDBOX_HOST}).wrap(network)

    client = BrokerClient(guarded, f"https://{SANDBOX_HOST}")
    say(f"client built for https://{SANDBOX_HOST}: allowed")
    for url in (f"https://{LIVE_HOST}", f"https://{SANDBOX_HOST}@{LIVE_HOST}", f"http://{SANDBOX_HOST}"):
        try:
            BrokerClient(guarded, url)
        except SafetyViolation as exc:
            say(f"client for {url}: {exc}")
    say(f"requests that reached the in-memory network so far: {len(network.requests)}")
    try:
        BrokerClient(network, f"https://{SANDBOX_HOST}")  # type: ignore[arg-type]
    except SafetyViolation as exc:
        say(f"unguarded transport: {exc}")
    return OrderBook(client), sandbox


def demo_orders(book: OrderBook, broker: FakeBroker, prices: list[float]) -> None:
    section(2, "Order state machine: reconcile, never resend")
    broker.max_fill_per_match = 4
    order = book.create_intent("SYN-A", "buy", 10, limit_price=round(prices[0] * 1.01, 2))
    say(f"{order.client_id} recorded as {order.state.value} before any broker call")
    book.submit(order.client_id)
    say(f"submitted once -> {order.state.value}")
    for price in prices[1:6]:
        for event in broker.match("SYN-A", price):
            book.on_fill(event)
            say(f"broker fill of {event.qty} -> {order.state.value}, {order.filled_qty}/{order.qty} filled")

    broker.max_fill_per_match = None
    broker.script(Outcome.LOST_RESPONSE)  # broker accepts the order, the reply is lost
    ambiguous = book.create_intent("SYN-A", "buy", 5, limit_price=round(prices[6] * 1.01, 2))
    book.submit(ambiguous.client_id)
    say(f"{ambiguous.client_id}: no reply from the broker -> {ambiguous.state.value}")
    try:
        book.submit(ambiguous.client_id)
    except IllegalTransition as exc:
        say(f"resend attempt refused: {exc}")
    broker.match("SYN-A", prices[7])  # the order fills at the broker while we cannot see it
    changed = book.reconcile()
    say(
        f"reconcile -> {ambiguous.state.value}, {ambiguous.filled_qty}/{ambiguous.qty} filled "
        f"({len(changed)} order updated from broker records)"
    )
    say(f"orders the broker actually received: {broker.place_requests_received} (no duplicate)")


def demo_risk() -> None:
    section(3, "Risk limits that can only tighten")
    limits = RiskLimits(  # illustrative values only
        max_position_fraction=0.20,
        max_gross_exposure_fraction=0.60,
        max_daily_loss_fraction=0.03,
        max_weekly_loss_fraction=0.06,
        max_orders_per_day=10,
    )
    checker = RiskLimitChecker(limits)
    pf = PortfolioView(equity=10_000, settled_cash=8_000, positions={"SYN-B": 30}, prices={"SYN-B": 50.0})
    small = checker.check(ProposedOrder("SYN-A", "buy", 10, 100.0), pf)
    say(f"buy 10 SYN-A at 100 (illustrative units): allowed={small.allowed}")
    big = checker.check(ProposedOrder("SYN-A", "buy", 90, 100.0), pf)
    say(f"buy 90 SYN-A at 100: allowed={big.allowed}")
    for reason in big.reasons:
        say(f"  - {reason}")
    try:
        checker.update(RiskLimits(0.50, 0.60, 0.03, 0.06, 10), requested_by="operator")
    except LimitLooseningRefused as exc:
        say(f"loosening request: {exc}")
    checker.update(RiskLimits(0.15, 0.50, 0.03, 0.06, 10), requested_by="operator")
    say(f"tightening request: accepted; change log has {len(checker.change_log)} entries (both kept)")

    losing_day = PortfolioView(
        equity=10_000, settled_cash=8_000, positions={"SYN-B": 30}, prices={"SYN-B": 50.0}, realized_pnl_today=-400
    )
    entry = checker.check(ProposedOrder("SYN-A", "buy", 5, 100.0), losing_day)
    exit_ = checker.check(ProposedOrder("SYN-B", "sell", 30, 50.0), losing_day)
    say(f"after a synthetic loss past the daily breaker: new entry allowed={entry.allowed} ({entry.reasons[0]})")
    say(f"protective exit allowed={exit_.allowed} (exits are never blocked by entry limits)")


def demo_control(state_dir: Path) -> Controller:
    section(4, "Stop/lock controller that defaults to stopped")
    ctl = Controller(state_dir)
    say(f"fresh start, no state file -> {ctl.state.value}")
    ctl.start()
    say(f"operator starts -> {ctl.state.value}")
    report = ctl.emergency_stop("demo: operator pressed emergency stop", flatten=lambda: True)
    say(f"emergency stop -> {ctl.state.value}; {report.detail}; lock file '{ctl.lock_path.name}' written")
    restarted = Controller(state_dir)  # simulates a process restart
    say(f"after restart -> {restarted.state.value}, locked={restarted.is_locked()}")
    try:
        restarted.start()
    except ControlError as exc:
        say(f"start refused: {exc}")
    try:
        restarted.reset("reset", flat=True, reconciled=False)
    except ControlError as exc:
        say(str(exc))
    restarted.reset("RESET", flat=True, reconciled=True)
    say(f"reset with phrase, flat and reconciled -> {restarted.state.value} (reset never restarts)")
    restarted.lock_path.write_text("kill file created by an operator script", encoding="utf-8")
    say(f"external kill file appears -> locked={restarted.is_locked()}, state={restarted.state.value}")
    return restarted


def demo_readiness(ctl: Controller, book: OrderBook) -> None:
    section(5, "Readiness checks: all must pass, and the report says why not")
    status = {"round_trip_verified": False, "feed_broken": True}

    def data_feed() -> CheckResult:
        if status["feed_broken"]:
            raise TimeoutError("quote source did not answer")  # a crashing check fails closed
        return CheckResult.ok("fresh")

    source_files = sorted((HERE / "safety_patterns").glob("*.py"))
    source_check = SourceHashCheck(source_files)
    source_check.pin()  # in real use: pin right after the offline validation passes

    registry = ReadinessRegistry()
    registry.register(
        "broker_round_trip",
        "a sandbox place/cancel round trip was verified",
        lambda: CheckResult(status["round_trip_verified"], "verified" if status["round_trip_verified"] else "not verified yet"),
    )
    registry.register(
        "not_locked", "no emergency lock", lambda: CheckResult(not ctl.is_locked(), "lock engaged" if ctl.is_locked() else "clear")
    )
    registry.register(
        "no_unknown_orders", "every order state is known", lambda: CheckResult(not book.unknown_orders(), f"{len(book.unknown_orders())} unknown")
    )
    registry.register("execution_code_unchanged", "execution-path files match the validated version", source_check)
    registry.register("data_feed", "market data is fresh", data_feed)
    for line in registry.evaluate().summary().splitlines():
        say(line)

    say("operator verifies the round trip, resets the lock, the feed recovers:")
    status["round_trip_verified"], status["feed_broken"] = True, False
    ctl.reset("RESET", flat=True, reconciled=True)
    say(registry.evaluate().summary().splitlines()[-1])


def demo_ledgers(prices: list[float]) -> None:
    section(6, "Evidence ledgers that refuse to mix")
    backtest, shadow, paper = (Ledger(kind) for kind in EvidenceKind)
    backtest.record(TradeRecord(EvidenceKind.BACKTEST, "SYN-A", 10, prices[10], prices[15]))
    shadow.record(TradeRecord(EvidenceKind.SHADOW, "SYN-A", 10, prices[20], prices[25]))
    paper.record(TradeRecord(EvidenceKind.PAPER, "SYN-A", 10, prices[30], prices[35]))
    say(f"ledgers: {backtest.label}, {shadow.label}, {paper.label}")
    try:
        backtest.record(TradeRecord(EvidenceKind.SHADOW, "SYN-A", 10, prices[40], prices[45]))
    except MixedEvidenceError as exc:
        say(str(exc))
    try:
        _ = backtest + paper
    except MixedEvidenceError as exc:
        say(str(exc))


def demo_fdr() -> None:
    section(7, "False-discovery-rate control on pure noise")
    market = synthetic_prices.log_returns(synthetic_prices.random_walk(501, seed=2026))
    strategies = fdr.toy_random_strategies(market, 400, seed=7)
    result = fdr.evaluate_search(strategies, q=0.05, alpha=0.05)
    say(f"{result.n_tested} toy random-position strategies on a driftless synthetic random walk")
    say("true number of real edges: 0 (by construction)")
    say(f"raw p < {result.alpha}: {result.raw_hits} 'winners' (chance alone predicts about {result.alpha * result.n_tested:.0f})")
    say(f"Benjamini-Hochberg at q = {result.q}: {result.bh_discoveries} discoveries")
    say(f"smallest p-value: {result.smallest_p:.4f}")
    say("on pure noise nothing should survive; a survivor here would point to a bug or a leak")


def main() -> int:
    print("Safety patterns walkthrough (synthetic data, in-memory fake broker, no network)")
    prices = synthetic_prices.random_walk(60, seed=11)
    book, broker = demo_host_guard()
    demo_orders(book, broker, prices)
    demo_risk()
    with tempfile.TemporaryDirectory(prefix="safety-demo-") as tmp:
        ctl = demo_control(Path(tmp))
        demo_readiness(ctl, book)
    demo_ledgers(prices)
    demo_fdr()
    print()
    print("Done. Nothing here can trade: the broker is a Python object and the data is noise.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
