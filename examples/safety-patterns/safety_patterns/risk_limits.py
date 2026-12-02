"""Pattern 3: risk limits that can only tighten, with loss circuit breakers.

- ``RiskLimitChecker.check`` lists *every* reason an order is refused, not
  just the first, so an operator sees the whole picture at once.
- Orders that only reduce an existing position (exits) are exempt from the
  entry-only limits. A tripped loss breaker blocks new entries but never
  blocks a protective exit.
- ``RiskLimitChecker.update`` accepts a change only if no field gets looser.
  Loosening is not an operation of the running system; it needs a new,
  separately approved configuration. Every request, accepted or refused, is
  written to ``change_log``.

All numbers in this repository's examples are illustrative.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, fields


class LimitLooseningRefused(PermissionError):
    """A limit change would have made at least one limit looser."""


@dataclass(frozen=True)
class RiskLimits:
    max_position_fraction: float  # largest single-symbol position, fraction of equity
    max_gross_exposure_fraction: float  # sum of absolute position values, fraction of equity
    max_daily_loss_fraction: float  # realized loss today that trips the daily breaker
    max_weekly_loss_fraction: float  # realized loss this week that trips the weekly breaker
    max_orders_per_day: int
    allow_short: bool = False

    def __post_init__(self) -> None:
        for name in (
            "max_position_fraction",
            "max_gross_exposure_fraction",
            "max_daily_loss_fraction",
            "max_weekly_loss_fraction",
        ):
            value = getattr(self, name)
            if not 0 < value <= 1:
                raise ValueError(f"{name} must be in (0, 1], got {value}")
        if self.max_orders_per_day < 0:
            raise ValueError("max_orders_per_day must be non-negative")

    def looser_fields(self, proposed: RiskLimits) -> list[str]:
        """Names of the fields where ``proposed`` is looser than ``self``."""
        looser = []
        for f in fields(self):
            current, new = getattr(self, f.name), getattr(proposed, f.name)
            if isinstance(current, bool):
                if new and not current:  # False -> True loosens
                    looser.append(f.name)
            elif new > current:
                looser.append(f.name)
        return looser


@dataclass(frozen=True)
class ProposedOrder:
    symbol: str
    side: str  # "buy" or "sell"
    qty: int
    price: float


@dataclass(frozen=True)
class PortfolioView:
    equity: float
    settled_cash: float
    positions: Mapping[str, int] = field(default_factory=dict)  # signed quantities
    prices: Mapping[str, float] = field(default_factory=dict)
    realized_pnl_today: float = 0.0
    realized_pnl_week: float = 0.0
    orders_today: int = 0


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reasons: tuple[str, ...]
    risk_reducing: bool


@dataclass(frozen=True)
class LimitChange:
    sequence: int
    requested_by: str
    accepted: bool
    detail: str


class RiskLimitChecker:
    def __init__(self, limits: RiskLimits) -> None:
        self._limits = limits
        self.change_log: list[LimitChange] = []

    @property
    def limits(self) -> RiskLimits:
        return self._limits

    def update(self, proposed: RiskLimits, *, requested_by: str) -> LimitChange:
        """Apply ``proposed`` if nothing loosens; otherwise log and refuse."""
        looser = self._limits.looser_fields(proposed)
        seq = len(self.change_log) + 1
        if looser:
            entry = LimitChange(seq, requested_by, False, "refused; would loosen: " + ", ".join(looser))
            self.change_log.append(entry)
            raise LimitLooseningRefused(entry.detail)
        entry = LimitChange(seq, requested_by, True, "accepted; no limit loosened")
        self.change_log.append(entry)
        self._limits = proposed
        return entry

    def tripped_breakers(self, pf: PortfolioView) -> list[str]:
        tripped = []
        if -pf.realized_pnl_today >= self._limits.max_daily_loss_fraction * pf.equity:
            tripped.append("daily loss limit reached: new entries blocked until the next day")
        if -pf.realized_pnl_week >= self._limits.max_weekly_loss_fraction * pf.equity:
            tripped.append("weekly loss limit reached: new entries blocked until the next week")
        return tripped

    def check(self, order: ProposedOrder, pf: PortfolioView) -> Decision:
        limits = self._limits
        reasons: list[str] = []
        if order.side not in ("buy", "sell"):
            return Decision(False, ("side must be 'buy' or 'sell'",), False)
        if order.qty <= 0 or order.price <= 0:
            return Decision(False, ("quantity and price must be positive",), False)

        current = pf.positions.get(order.symbol, 0)
        after = current + (order.qty if order.side == "buy" else -order.qty)
        same_direction = after == 0 or (after > 0) == (current > 0)
        risk_reducing = current != 0 and abs(after) < abs(current) and same_direction
        if risk_reducing:
            return Decision(True, (), True)  # exits are never blocked by entry limits

        reasons.extend(self.tripped_breakers(pf))
        if pf.orders_today >= limits.max_orders_per_day:
            reasons.append(f"daily order count reached ({limits.max_orders_per_day})")
        if after < 0 and not limits.allow_short:
            reasons.append("short positions are not allowed")
        position_value = abs(after) * order.price
        if position_value > limits.max_position_fraction * pf.equity:
            reasons.append(
                f"position would be {position_value / pf.equity:.1%} of equity; "
                f"limit {limits.max_position_fraction:.1%}"
            )
        gross = position_value + sum(
            abs(qty) * pf.prices.get(sym, 0.0) for sym, qty in pf.positions.items() if sym != order.symbol
        )
        if gross > limits.max_gross_exposure_fraction * pf.equity:
            reasons.append(
                f"gross exposure would be {gross / pf.equity:.1%} of equity; "
                f"limit {limits.max_gross_exposure_fraction:.1%}"
            )
        if order.side == "buy" and order.qty * order.price > pf.settled_cash:
            reasons.append("buy exceeds settled cash (no margin, no unsettled proceeds)")
        return Decision(not reasons, tuple(reasons), False)
