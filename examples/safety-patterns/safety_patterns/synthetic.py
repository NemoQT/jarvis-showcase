"""Seeded synthetic price series for the showcase examples.

Every series here is random noise by construction: a geometric random walk
driven by a seeded pseudo-random generator. No market data is downloaded,
stored or imitated, and the symbols are invented.

Normal draws use the Box-Muller transform on ``Random.random()``, whose
output Python guarantees to be reproducible across versions for a given
seed, so the same seed gives the same series on every supported Python.

Run ``python -m safety_patterns.synthetic --days 5`` to print a small CSV sample.
"""

from __future__ import annotations

import argparse
import math
import random
from collections.abc import Sequence

SYNTHETIC_SYMBOLS: tuple[str, ...] = ("SYN-A", "SYN-B", "SYN-C")
"""Invented symbols. They do not refer to any listed security."""

DATA_LABEL = "synthetic random walk (not market data)"


def standard_normals(rng: random.Random, n: int) -> list[float]:
    """Return ``n`` independent standard normal draws (Box-Muller)."""
    if n < 0:
        raise ValueError("n must be non-negative")
    out: list[float] = []
    while len(out) < n:
        u1 = 1.0 - rng.random()  # in (0, 1], so log(u1) is finite
        u2 = rng.random()
        radius = math.sqrt(-2.0 * math.log(u1))
        out.append(radius * math.cos(2.0 * math.pi * u2))
        out.append(radius * math.sin(2.0 * math.pi * u2))
    return out[:n]


def random_walk(
    n_days: int,
    *,
    seed: int | str,
    start: float = 100.0,
    daily_vol: float = 0.01,
    drift: float = 0.0,
) -> list[float]:
    """Return ``n_days`` prices of a geometric random walk.

    Log returns are normal with mean ``drift`` and standard deviation
    ``daily_vol``. With the default ``drift=0`` the series has no trend to
    find: any "edge" measured on it is luck.
    """
    if n_days < 1:
        raise ValueError("n_days must be at least 1")
    if start <= 0 or daily_vol < 0:
        raise ValueError("start must be positive and daily_vol non-negative")
    rng = random.Random(seed)
    prices = [float(start)]
    for z in standard_normals(rng, n_days - 1):
        prices.append(prices[-1] * math.exp(drift + daily_vol * z))
    return prices


def simple_returns(prices: Sequence[float]) -> list[float]:
    """Day-over-day simple returns; one fewer value than ``prices``."""
    return [b / a - 1.0 for a, b in zip(prices, prices[1:])]


def log_returns(prices: Sequence[float]) -> list[float]:
    """Day-over-day log returns; one fewer value than ``prices``."""
    return [math.log(b / a) for a, b in zip(prices, prices[1:])]


def universe(
    symbols: Sequence[str] = SYNTHETIC_SYMBOLS,
    *,
    n_days: int = 250,
    seed: int = 7,
    daily_vol: float = 0.01,
) -> dict[str, list[float]]:
    """Independent random walks, one per invented symbol.

    Each symbol's generator is seeded with ``"<seed>:<symbol>"``. String
    seeds are hashed deterministically by ``random.Random``, so the result
    does not depend on Python's per-process hash randomization.
    """
    return {
        symbol: random_walk(n_days, seed=f"{seed}:{symbol}", daily_vol=daily_vol)
        for symbol in symbols
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print seeded synthetic prices as CSV.")
    parser.add_argument("--days", type=int, default=10, help="prices per symbol (default 10)")
    parser.add_argument("--seed", type=int, default=7, help="generator seed (default 7)")
    args = parser.parse_args(argv)

    series = universe(n_days=args.days, seed=args.seed)
    print(f"# {DATA_LABEL}; seed={args.seed}")
    print("day,symbol,price")
    for symbol, prices in series.items():
        for day, price in enumerate(prices):
            print(f"{day},{symbol},{price:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
