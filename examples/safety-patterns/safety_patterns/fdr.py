"""Pattern 7: false-discovery-rate control (Benjamini-Hochberg) on pure noise.

Test enough ideas and some will look significant by chance alone: at a 5 %
threshold, about 1 in 20 ideas with no real effect passes. Benjamini and
Hochberg (1995) control the expected share of false discoveries among the
ideas a search accepts.

The demo builds toy "strategies" that take random long, flat or short
positions on a driftless synthetic random walk. None of them can have a
real edge, so the correct number of discoveries is zero. A plain 5 % filter
still "finds" some; BH almost always finds none. If something survives on
pure noise, suspect a bug or data leakage before celebrating.

The test statistic is a z-score for "mean return is zero", using the normal
approximation, which is adequate for the few hundred observations used
here. Real research would also need to handle autocorrelation, overlapping
holding periods and dependence between strategies.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass


def two_sided_normal_p(z: float) -> float:
    """P(|Z| >= |z|) for a standard normal Z."""
    return math.erfc(abs(z) / math.sqrt(2.0))


def mean_zero_test(returns: Sequence[float]) -> tuple[float, float]:
    """Return (z, two-sided p) for the null hypothesis that the mean is zero."""
    n = len(returns)
    if n < 2:
        raise ValueError("need at least two observations")
    mean = sum(returns) / n
    var = sum((r - mean) ** 2 for r in returns) / (n - 1)
    if var == 0:
        return (0.0, 1.0) if mean == 0 else (math.copysign(math.inf, mean), 0.0)
    z = mean / math.sqrt(var / n)
    return z, two_sided_normal_p(z)


def bh_adjusted(p_values: Sequence[float]) -> list[float]:
    """Benjamini-Hochberg adjusted p-values, in the input order."""
    m = len(p_values)
    if any(not 0.0 <= p <= 1.0 for p in p_values):
        raise ValueError("p-values must lie in [0, 1]")
    order = sorted(range(m), key=lambda i: p_values[i])
    adjusted = [0.0] * m
    running_min = 1.0
    for rank in range(m, 0, -1):  # largest p first
        i = order[rank - 1]
        running_min = min(running_min, p_values[i] * m / rank)
        adjusted[i] = running_min
    return adjusted


def benjamini_hochberg(p_values: Sequence[float], q: float = 0.05) -> list[bool]:
    """True where the hypothesis is rejected (a 'discovery') at FDR level q."""
    if not 0.0 < q < 1.0:
        raise ValueError("q must be between 0 and 1")
    return [p_adj <= q for p_adj in bh_adjusted(p_values)]


def toy_random_strategies(
    market_returns: Sequence[float], n_strategies: int, *, seed: int
) -> list[list[float]]:
    """Daily returns of toy strategies with random positions in {-1, 0, +1}.

    Positions are drawn independently of the market, so every strategy's
    true mean return is zero. This is a placeholder, not a trading idea.
    """
    rng = random.Random(seed)
    out = []
    for _ in range(n_strategies):
        positions = [int(rng.random() * 3) - 1 for _ in market_returns]
        out.append([pos * r for pos, r in zip(positions, market_returns) if pos != 0])
    return out


@dataclass(frozen=True)
class SearchResult:
    n_tested: int
    raw_hits: int  # p < alpha with no correction
    bh_discoveries: int  # survivors of Benjamini-Hochberg at level q
    smallest_p: float
    alpha: float
    q: float


def evaluate_search(
    strategy_returns: Sequence[Sequence[float]], *, q: float = 0.05, alpha: float = 0.05
) -> SearchResult:
    p_values = [mean_zero_test(r)[1] for r in strategy_returns]
    return SearchResult(
        n_tested=len(p_values),
        raw_hits=sum(p < alpha for p in p_values),
        bh_discoveries=sum(benjamini_hochberg(p_values, q)),
        smallest_p=min(p_values),
        alpha=alpha,
        q=q,
    )
