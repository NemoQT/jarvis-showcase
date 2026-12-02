"""Pattern 1: sandbox-only host guard.

Every outbound request goes through a transport. Wrapping that transport in
a guard means a request to any host outside an explicit allow-list fails
*before* the underlying transport is called. A wrong base URL, a copied
configuration or a typo therefore cannot reach a non-sandbox endpoint.

The guard is deliberately strict:
- the allow-list is exact host names, with no wildcards;
- only HTTPS is accepted by default;
- the host is taken from the parsed URL, so tricks such as
  ``https://sandbox.example.test@other.example.test/`` are judged by the
  real destination (``other.example.test``), not by the text before ``@``.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping
from typing import Any, Protocol
from urllib.parse import urlsplit  # string parsing only; no network access


class SafetyViolation(RuntimeError):
    """Raised when an action would leave the permitted environment."""


class Transport(Protocol):
    """Anything that can send a request. Real code would wrap an HTTP client."""

    def send(
        self, method: str, url: str, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]: ...


def _normalize(host: str) -> str:
    return host.strip().lower().rstrip(".")


class HostGuard:
    """Allow requests only to an explicit set of host names."""

    def __init__(self, allowed_hosts: Iterable[str], *, require_https: bool = True) -> None:
        hosts = frozenset(_normalize(h) for h in allowed_hosts)
        if not hosts or "" in hosts:
            raise ValueError("the allow-list must name at least one non-empty host")
        if any("*" in h for h in hosts):
            raise ValueError("wildcards are not allowed; list each host explicitly")
        self._allowed = hosts
        self._require_https = require_https

    @property
    def allowed_hosts(self) -> frozenset[str]:
        return self._allowed

    def check_url(self, url: str) -> str:
        """Return the URL's host if it is allowed; raise ``SafetyViolation`` if not."""
        parts = urlsplit(url)
        if self._require_https and parts.scheme != "https":
            raise SafetyViolation(f"refused scheme {parts.scheme or '<none>'!r}: HTTPS only")
        host = _normalize(parts.hostname or "")
        if host not in self._allowed:
            raise SafetyViolation(
                f"refused host {host or '<none>'!r}: not in the sandbox allow-list"
            )
        return host

    def wrap(self, transport: Transport) -> GuardedTransport:
        return GuardedTransport(self, transport)


class GuardedTransport:
    """A transport that checks the host before delegating."""

    def __init__(self, guard: HostGuard, inner: Transport) -> None:
        if not isinstance(guard, HostGuard):
            raise TypeError("guard must be a HostGuard")
        self.guard = guard
        self._inner = inner

    def send(
        self, method: str, url: str, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        self.guard.check_url(url)  # raises before the inner transport sees anything
        return self._inner.send(method, url, payload)


def require_env(name: str, expected: str, environ: Mapping[str, str] | None = None) -> None:
    """Refuse to start unless environment variable ``name`` equals ``expected``.

    The actual value is never echoed in the error, because configuration
    values can be sensitive.
    """
    env = os.environ if environ is None else environ
    actual = env.get(name)
    if actual is None:
        raise SafetyViolation(f"{name} is not set; expected {expected!r}; refusing to start")
    if actual != expected:
        raise SafetyViolation(f"{name} is not {expected!r}; refusing to start")
