"""Pattern 2: an order state machine that reconciles instead of resending.

Rules this module enforces:

1. Every order is recorded as an INTENT, with its own client order ID,
   before anything is sent to the broker.
2. An order is submitted at most once. There is no resend operation.
3. If the broker does not answer, the order becomes UNKNOWN. It may exist at
   the broker or it may not. Sending it again could double the position, so
   the only way forward is to reconcile against the broker's own records.
4. Fills are booked only from broker events or broker records, and a fill
   can never exceed the order quantity.
5. Only the transitions listed in ``ALLOWED_TRANSITIONS`` can happen.
   Terminal states never change again.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol

from .fake_broker import BrokerTimeout, FillEvent


class OrderState(str, Enum):
    INTENT = "INTENT"
    SUBMITTED = "SUBMITTED"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    UNKNOWN = "UNKNOWN"
    NOT_PLACED = "NOT_PLACED"  # reconciliation proved the broker never received it


S = OrderState
TERMINAL: frozenset[OrderState] = frozenset({S.FILLED, S.CANCELLED, S.REJECTED, S.NOT_PLACED})

ALLOWED_TRANSITIONS: dict[OrderState, frozenset[OrderState]] = {
    S.INTENT: frozenset({S.SUBMITTED, S.CANCELLED}),
    S.SUBMITTED: frozenset({S.ACKNOWLEDGED, S.REJECTED, S.UNKNOWN}),
    S.ACKNOWLEDGED: frozenset({S.PARTIALLY_FILLED, S.FILLED, S.CANCELLED, S.UNKNOWN}),
    S.PARTIALLY_FILLED: frozenset({S.PARTIALLY_FILLED, S.FILLED, S.CANCELLED, S.UNKNOWN}),
    S.UNKNOWN: frozenset(
        {S.ACKNOWLEDGED, S.PARTIALLY_FILLED, S.FILLED, S.CANCELLED, S.REJECTED, S.NOT_PLACED}
    ),
    **{state: frozenset() for state in TERMINAL},
}

_BROKER_STATUS = {
    "open": S.ACKNOWLEDGED,
    "partially_filled": S.PARTIALLY_FILLED,
    "filled": S.FILLED,
    "cancelled": S.CANCELLED,
    "rejected": S.REJECTED,
}


class IllegalTransition(RuntimeError):
    """The requested change is not allowed from the order's current state."""


class Broker(Protocol):
    def place(self, client_id: str, symbol: str, side: str, qty: int, limit_price: float) -> dict[str, Any]: ...
    def cancel(self, client_id: str) -> dict[str, Any]: ...
    def list_orders(self) -> dict[str, Any]: ...


@dataclass
class Order:
    client_id: str
    symbol: str
    side: str
    qty: int
    limit_price: float
    state: OrderState = S.INTENT
    filled_qty: int = 0
    avg_fill_price: float = 0.0
    history: list[OrderState] = field(default_factory=lambda: [S.INTENT])
    note: str = ""

    @property
    def remaining(self) -> int:
        return self.qty - self.filled_qty

    @property
    def is_open(self) -> bool:
        return self.state not in TERMINAL


class OrderBook:
    """Owns local order state and talks to the broker through ``Broker``."""

    def __init__(self, broker: Broker, *, id_prefix: str = "ord") -> None:
        self._broker = broker
        self._prefix = id_prefix
        self._seq = 0
        self._orders: dict[str, Order] = {}

    # -- queries --------------------------------------------------------
    def get(self, client_id: str) -> Order:
        try:
            return self._orders[client_id]
        except KeyError:
            raise KeyError(f"no order with client_id {client_id!r}") from None

    def orders(self) -> list[Order]:
        return list(self._orders.values())

    def unknown_orders(self) -> list[Order]:
        return [o for o in self._orders.values() if o.state is S.UNKNOWN]

    # -- lifecycle --------------------------------------------------------
    def create_intent(self, symbol: str, side: str, qty: int, limit_price: float) -> Order:
        """Record the order locally. Nothing is sent yet."""
        if side not in ("buy", "sell"):
            raise ValueError("side must be 'buy' or 'sell'")
        if not isinstance(qty, int) or qty <= 0:
            raise ValueError("qty must be a positive integer")
        if limit_price <= 0:
            raise ValueError("limit_price must be positive")
        self._seq += 1
        client_id = f"{self._prefix}-{self._seq:06d}"
        order = Order(client_id, symbol, side, qty, float(limit_price))
        self._orders[client_id] = order
        return order

    def submit(self, client_id: str) -> Order:
        """Send an INTENT to the broker once. Any other state is refused."""
        order = self.get(client_id)
        if order.state is not S.INTENT:
            raise IllegalTransition(
                f"{client_id} is {order.state.value}; only an INTENT can be submitted, "
                "and orders are never resent"
            )
        self._move(order, S.SUBMITTED)
        try:
            reply = self._broker.place(order.client_id, order.symbol, order.side, order.qty, order.limit_price)
        except BrokerTimeout:
            self._move(order, S.UNKNOWN, "no reply; reconcile before doing anything else")
            return order
        if reply.get("status") == "rejected":
            self._move(order, S.REJECTED, reply.get("reason", ""))
        elif reply.get("status") in _BROKER_STATUS:
            self._move(order, S.ACKNOWLEDGED)
        else:
            # Anything unexpected is treated as unknown, never as success.
            self._move(order, S.UNKNOWN, f"unexpected reply status {reply.get('status')!r}")
        return order

    def on_fill(self, event: FillEvent) -> Order:
        """Book a broker fill event against an acknowledged order."""
        order = self.get(event.client_id)
        if order.state not in (S.ACKNOWLEDGED, S.PARTIALLY_FILLED):
            raise IllegalTransition(
                f"fill for {order.client_id} in state {order.state.value}; reconcile first"
            )
        if event.qty <= 0 or event.qty > order.remaining:
            raise ValueError(f"fill of {event.qty} exceeds the remaining {order.remaining}")
        total = order.filled_qty + event.qty
        order.avg_fill_price = (order.avg_fill_price * order.filled_qty + event.price * event.qty) / total
        order.filled_qty = total
        self._move(order, S.FILLED if order.remaining == 0 else S.PARTIALLY_FILLED)
        return order

    def cancel(self, client_id: str) -> Order:
        order = self.get(client_id)
        if order.state is S.INTENT:
            self._move(order, S.CANCELLED, "cancelled before submission")
            return order
        if order.state is S.UNKNOWN:
            raise IllegalTransition(f"{client_id} is UNKNOWN; reconcile before cancelling")
        if order.state not in (S.ACKNOWLEDGED, S.PARTIALLY_FILLED):
            raise IllegalTransition(f"{client_id} is {order.state.value}; nothing to cancel")
        reply = self._broker.cancel(client_id)
        self._adopt(order, reply)  # book whatever the broker confirms, fills included
        return order

    def reconcile(self) -> list[Order]:
        """Bring every open order in line with the broker's records.

        UNKNOWN orders found at the broker adopt the broker's state. UNKNOWN
        orders absent from a *complete* broker listing become NOT_PLACED;
        if the listing might be partial they stay UNKNOWN. Returns the
        orders whose state changed.
        """
        snapshot = self._broker.list_orders()
        views = {v["client_id"]: v for v in snapshot.get("orders", [])}
        complete = bool(snapshot.get("complete", False))
        changed: list[Order] = []
        for order in self._orders.values():
            if order.state not in (S.UNKNOWN, S.ACKNOWLEDGED, S.PARTIALLY_FILLED):
                continue
            before = (order.state, order.filled_qty)
            view = views.get(order.client_id)
            if view is None:
                if order.state is S.UNKNOWN and complete:
                    self._move(order, S.NOT_PLACED, "broker has no record; a new intent may be created")
            else:
                self._adopt(order, view)
            if (order.state, order.filled_qty) != before:
                changed.append(order)
        return changed

    # -- internals --------------------------------------------------------
    def _adopt(self, order: Order, view: dict[str, Any]) -> None:
        target = _BROKER_STATUS.get(view.get("status", ""))
        if target is None:
            return
        broker_filled = int(view.get("filled_qty", 0))
        if broker_filled > order.qty:
            raise ValueError(f"broker reports {broker_filled} filled on an order for {order.qty}")
        if broker_filled > order.filled_qty:
            order.filled_qty = broker_filled
            order.avg_fill_price = float(view.get("avg_price", 0.0))
        if target is not order.state:
            self._move(order, target, "reconciled with broker records")

    def _move(self, order: Order, new: OrderState, note: str = "") -> None:
        if new not in ALLOWED_TRANSITIONS[order.state]:
            raise IllegalTransition(f"{order.client_id}: {order.state.value} -> {new.value} is not allowed")
        order.state = new
        order.history.append(new)
        if note:
            order.note = note


def transitions(history: Iterable[OrderState]) -> list[tuple[OrderState, OrderState]]:
    """Consecutive (from, to) pairs of a history, for audits and tests."""
    items = list(history)
    return list(zip(items, items[1:]))
