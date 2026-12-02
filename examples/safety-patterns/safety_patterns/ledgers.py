"""Pattern 6: evidence ledgers that refuse to mix.

Results from different kinds of evidence answer different questions:

- BACKTEST: historical simulation. Says what *would have* happened.
- SHADOW:   simulated fills at live quotes, with no broker orders.
- PAPER:    orders placed with a broker sandbox that uses test funds.

Adding a shadow trade to a backtest, or summing paper and backtest results
into one number, produces a figure that means nothing and tends to look
better than any of its parts. Here each ledger has one kind, and every
attempt to record or combine across kinds raises ``MixedEvidenceError``.
Every summary carries its kind and data label.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum


class EvidenceKind(str, Enum):
    BACKTEST = "BACKTEST"
    SHADOW = "SHADOW"
    PAPER = "PAPER"


class MixedEvidenceError(TypeError):
    """Two kinds of evidence were about to be mixed."""


@dataclass(frozen=True)
class TradeRecord:
    kind: EvidenceKind
    symbol: str
    qty: int
    entry_price: float
    exit_price: float

    @property
    def return_fraction(self) -> float:
        """Return of a long trade as a fraction of its entry price."""
        return self.exit_price / self.entry_price - 1.0


class Ledger:
    def __init__(self, kind: EvidenceKind, *, data_label: str = "synthetic") -> None:
        if not isinstance(kind, EvidenceKind):
            raise TypeError("kind must be an EvidenceKind")
        self.kind = kind
        self.data_label = data_label
        self._trades: list[TradeRecord] = []

    @property
    def label(self) -> str:
        return f"{self.kind.value} ({self.data_label})"

    def record(self, trade: TradeRecord) -> None:
        if trade.kind is not self.kind:
            raise MixedEvidenceError(
                f"refused: a {trade.kind.value} trade cannot go into a {self.kind.value} ledger"
            )
        self._trades.append(trade)

    def trades(self) -> list[TradeRecord]:
        return list(self._trades)

    def returns(self) -> list[float]:
        return [t.return_fraction for t in self._trades]

    def __len__(self) -> int:
        return len(self._trades)

    def merge(self, other: Ledger) -> Ledger:
        if other.kind is not self.kind or other.data_label != self.data_label:
            raise MixedEvidenceError(f"refused: cannot combine {self.label} with {other.label}")
        merged = Ledger(self.kind, data_label=self.data_label)
        merged._trades = self._trades + other._trades
        return merged

    __add__ = merge

    def summary(self) -> dict[str, object]:
        rets = self.returns()
        return {
            "label": self.label,
            "kind": self.kind.value,
            "trades": len(rets),
            "mean_return": sum(rets) / len(rets) if rets else None,
        }


def combine(ledgers: Iterable[Ledger]) -> Ledger:
    """Merge ledgers of one kind. Mixed kinds are refused."""
    items = list(ledgers)
    if not items:
        raise ValueError("nothing to combine")
    result = items[0]
    for ledger in items[1:]:
        result = result.merge(ledger)
    return result
