"""A deterministic, in-memory fake broker and a guarded client for it.

Nothing in this module opens a socket. The "network" is a dictionary that
maps an invented host name to a ``FakeBroker`` object in the same process.
Host names use the reserved ``.test`` top-level domain, which never resolves
on the public internet.

The fake broker can be scripted to misbehave in the ways that matter for
safety code: it can reject an order, lose the request, or accept the order
and lose the reply (the ambiguous case that makes resending dangerous).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from enum import Enum
from typing import Any
from urllib.parse import urlsplit

from .host_guard import GuardedTransport, HostGuard, SafetyViolation

SANDBOX_HOST = "sandbox.fake-broker.test"
SANDBOX_URL = f"https://{SANDBOX_HOST}"


class BrokerTimeout(Exception):
    """No reply arrived. The order may or may not exist at the broker."""


class Outcome(str, Enum):
    """Scripted behavior for the next order placement."""

    ACCEPT = "accept"
    REJECT = "reject"
    LOST_REQUEST = "lost_request"  # the request never reached the broker
    LOST_RESPONSE = "lost_response"  # the broker accepted it; the reply was lost


@dataclass
class BrokerOrder:
    client_id: str
    symbol: str
    side: str
    qty: int
    limit_price: float
    status: str = "open"  # open | partially_filled | filled | cancelled | rejected
    filled_qty: int = 0
    avg_price: float = 0.0
    reason: str = ""

    def view(self) -> dict[str, Any]:
        return {
            "client_id": self.client_id,
            "symbol": self.symbol,
            "side": self.side,
            "qty": self.qty,
            "limit_price": self.limit_price,
            "status": self.status,
            "filled_qty": self.filled_qty,
            "avg_price": self.avg_price,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class FillEvent:
    client_id: str
    qty: int
    price: float


class FakeBroker:
    """In-memory broker. Orders fill when a synthetic price crosses their limit."""

    def __init__(self, *, max_fill_per_match: int | None = None) -> None:
        self._orders: dict[str, BrokerOrder] = {}
        self._script: deque[Outcome] = deque()
        self.max_fill_per_match = max_fill_per_match
        self.place_requests_received = 0

    def script(self, *outcomes: Outcome) -> None:
        """Queue outcomes for the next placements; unscripted placements are accepted."""
        self._script.extend(outcomes)

    # -- request handling (called through InMemoryTransport) ---------------
    def handle(self, method: str, path: str, payload: dict[str, Any] | None) -> dict[str, Any]:
        if method == "POST" and path == "/orders":
            return self._place(payload or {})
        if method == "GET" and path == "/orders":
            return {"orders": [o.view() for o in self._orders.values()], "complete": True}
        if method == "DELETE" and path.startswith("/orders/"):
            return self._cancel(path.rsplit("/", 1)[1])
        raise ValueError(f"unknown route {method} {path}")

    def _place(self, p: dict[str, Any]) -> dict[str, Any]:
        outcome = self._script.popleft() if self._script else Outcome.ACCEPT
        if outcome is Outcome.LOST_REQUEST:
            raise BrokerTimeout("request lost before reaching the broker")
        self.place_requests_received += 1
        cid = p["client_id"]
        if cid in self._orders:
            # Real brokers refuse a reused client order ID; so does this one.
            return {"client_id": cid, "status": "duplicate_refused", "reason": "client_id already used"}
        order = BrokerOrder(cid, p["symbol"], p["side"], int(p["qty"]), float(p["limit_price"]))
        if outcome is Outcome.REJECT:
            order.status, order.reason = "rejected", "rejected by fake broker"
        self._orders[cid] = order
        if outcome is Outcome.LOST_RESPONSE:
            raise BrokerTimeout("order accepted, but the reply was lost")
        return order.view()

    def _cancel(self, cid: str) -> dict[str, Any]:
        order = self._orders.get(cid)
        if order is None:
            return {"client_id": cid, "status": "not_found"}
        if order.status in ("open", "partially_filled"):
            order.status = "cancelled"
        return order.view()

    # -- market simulation --------------------------------------------------
    def match(self, symbol: str, price: float) -> list[FillEvent]:
        """Fill open limit orders on ``symbol`` that ``price`` crosses."""
        events: list[FillEvent] = []
        for order in self._orders.values():
            if order.symbol != symbol or order.status not in ("open", "partially_filled"):
                continue
            crosses = price <= order.limit_price if order.side == "buy" else price >= order.limit_price
            if not crosses:
                continue
            remaining = order.qty - order.filled_qty
            qty = remaining if self.max_fill_per_match is None else min(remaining, self.max_fill_per_match)
            order.avg_price = (order.avg_price * order.filled_qty + price * qty) / (order.filled_qty + qty)
            order.filled_qty += qty
            order.status = "filled" if order.filled_qty == order.qty else "partially_filled"
            events.append(FillEvent(order.client_id, qty, price))
        return events

    def order(self, client_id: str) -> BrokerOrder | None:
        return self._orders.get(client_id)


class InMemoryTransport:
    """A 'network' that is a dictionary lookup. Unknown hosts are unreachable."""

    def __init__(self) -> None:
        self._hosts: dict[str, FakeBroker] = {}
        self.requests: list[tuple[str, str, str]] = []

    def register(self, host: str, broker: FakeBroker) -> None:
        self._hosts[host.lower()] = broker

    def send(self, method: str, url: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        self.requests.append((method, host, parts.path))
        broker = self._hosts.get(host)
        if broker is None:
            raise ConnectionError(f"no in-memory host named {host!r}")
        return broker.handle(method, parts.path, payload)


class BrokerClient:
    """Client used by the order book. It refuses to exist without a host guard."""

    def __init__(self, transport: GuardedTransport, base_url: str) -> None:
        if not isinstance(transport, GuardedTransport):
            raise SafetyViolation("refusing to build a broker client on an unguarded transport")
        transport.guard.check_url(base_url)  # fail at start-up, not at the first order
        self._transport = transport
        self._base = base_url.rstrip("/")

    def place(self, client_id: str, symbol: str, side: str, qty: int, limit_price: float) -> dict[str, Any]:
        payload = {"client_id": client_id, "symbol": symbol, "side": side, "qty": qty, "limit_price": limit_price}
        return self._transport.send("POST", f"{self._base}/orders", payload)

    def cancel(self, client_id: str) -> dict[str, Any]:
        return self._transport.send("DELETE", f"{self._base}/orders/{client_id}")

    def list_orders(self) -> dict[str, Any]:
        return self._transport.send("GET", f"{self._base}/orders")


def sandbox_client(broker: FakeBroker) -> tuple[BrokerClient, InMemoryTransport]:
    """Convenience: a guarded client wired to ``broker`` at the sandbox host."""
    network = InMemoryTransport()
    network.register(SANDBOX_HOST, broker)
    guarded = HostGuard({SANDBOX_HOST}).wrap(network)
    return BrokerClient(guarded, SANDBOX_URL), network
