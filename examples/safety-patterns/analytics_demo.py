"""Descriptive statistics on three SYNTHETIC evidence ledgers.

Run from this folder:  python analytics_demo.py

Toy random-entry trades on seeded random walks are recorded into separate
BACKTEST, SHADOW and PAPER ledgers, and each ledger is summarized on its
own. The numbers describe noise. They say nothing about JARVIS or about any
real strategy, and a positive average here is luck.
"""

from __future__ import annotations

import math
import random
import statistics
import sys
from collections.abc import Sequence
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from safety_patterns import synthetic  # noqa: E402
from safety_patterns.ledgers import EvidenceKind, Ledger, MixedEvidenceError, TradeRecord, combine  # noqa: E402

HOLD_DAYS = 5  # toy holding period, illustrative


def toy_ledger(kind: EvidenceKind, *, seed: int, n_trades: int) -> Ledger:
    """Random entries, fixed holding period, long only. A placeholder, not a strategy."""
    prices = synthetic.universe(n_days=400, seed=seed)
    rng = random.Random(seed)
    symbols = sorted(prices)
    ledger = Ledger(kind)
    for _ in range(n_trades):
        symbol = symbols[int(rng.random() * len(symbols))]
        entry = int(rng.random() * (len(prices[symbol]) - HOLD_DAYS))
        series = prices[symbol]
        ledger.record(TradeRecord(kind, symbol, 10, series[entry], series[entry + HOLD_DAYS]))
    return ledger


def max_drawdown(returns: Sequence[float]) -> float:
    """Largest peak-to-trough fall of the running sum of returns (0 if it never falls)."""
    peak = total = worst = 0.0
    for r in returns:
        total += r
        peak = max(peak, total)
        worst = max(worst, peak - total)
    return worst


def describe(returns: Sequence[float]) -> dict[str, float]:
    if not returns:
        raise ValueError("no trades to describe")
    bps = [r * 10_000 for r in returns]
    mean = statistics.fmean(bps)
    stdev = statistics.stdev(bps) if len(bps) > 1 else 0.0
    return {
        "trades": len(bps),
        "mean_bps": mean,
        "median_bps": statistics.median(bps),
        "stdev_bps": stdev,
        "share_positive": sum(b > 0 for b in bps) / len(bps),
        "worst_bps": min(bps),
        "best_bps": max(bps),
        "max_drawdown_bps": max_drawdown(bps),
        "t_stat": mean / (stdev / math.sqrt(len(bps))) if stdev > 0 else 0.0,
    }


def main() -> int:
    print("SYNTHETIC DATA ONLY: toy random-entry trades on seeded random walks.")
    print("These figures describe noise and say nothing about JARVIS or any real strategy.")
    print()
    ledgers = [
        toy_ledger(EvidenceKind.BACKTEST, seed=118, n_trades=300),
        toy_ledger(EvidenceKind.SHADOW, seed=218, n_trades=60),
        toy_ledger(EvidenceKind.PAPER, seed=318, n_trades=12),
    ]
    header = f"{'ledger':<24}{'trades':>7}{'mean':>9}{'median':>9}{'stdev':>9}{'pos.':>7}{'worst':>9}{'best':>9}{'max DD':>9}{'t':>7}"
    print(header)
    print("-" * len(header))
    for ledger in ledgers:
        s = describe(ledger.returns())
        print(
            f"{ledger.label:<24}{s['trades']:>7}{s['mean_bps']:>9.1f}{s['median_bps']:>9.1f}"
            f"{s['stdev_bps']:>9.1f}{s['share_positive']:>7.0%}{s['worst_bps']:>9.1f}"
            f"{s['best_bps']:>9.1f}{s['max_drawdown_bps']:>9.1f}{s['t_stat']:>7.2f}"
        )
    print()
    print("Units: basis points per trade (1 bp = 0.01 %). 'max DD' is on the running sum of trade returns.")
    print("The series have no trend, so any average here is luck. Even on noise |t| exceeds 2 about")
    print("1 time in 20, and a 12-trade ledger supports no conclusion at all.")
    try:
        combine(ledgers)
    except MixedEvidenceError as exc:
        print(f"Combining all three into one figure: {exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
