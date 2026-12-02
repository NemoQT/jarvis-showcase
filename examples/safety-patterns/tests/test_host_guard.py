from __future__ import annotations

import unittest

from safety_patterns.fake_broker import SANDBOX_HOST, BrokerClient, FakeBroker, InMemoryTransport
from safety_patterns.host_guard import HostGuard, SafetyViolation, require_env

OTHER_HOST = "live.fake-broker.test"


class RecordingTransport:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def send(self, method, url, payload=None):
        self.calls.append(url)
        return {"ok": True}


class HostGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.guard = HostGuard({SANDBOX_HOST})

    def test_allowed_host_passes_and_reaches_transport(self) -> None:
        inner = RecordingTransport()
        reply = self.guard.wrap(inner).send("GET", f"https://{SANDBOX_HOST}/orders")
        self.assertEqual(reply, {"ok": True})
        self.assertEqual(len(inner.calls), 1)

    def test_other_host_is_refused_before_the_transport_is_called(self) -> None:
        inner = RecordingTransport()
        with self.assertRaises(SafetyViolation):
            self.guard.wrap(inner).send("POST", f"https://{OTHER_HOST}/orders", {"qty": 1})
        self.assertEqual(inner.calls, [], "nothing may leave when the host is refused")

    def test_userinfo_trick_is_judged_by_the_real_destination(self) -> None:
        with self.assertRaises(SafetyViolation):
            self.guard.check_url(f"https://{SANDBOX_HOST}@{OTHER_HOST}/orders")

    def test_subdomain_and_lookalike_hosts_are_refused(self) -> None:
        for url in (
            f"https://evil.{SANDBOX_HOST}/",
            f"https://{SANDBOX_HOST}.evil.test/",
            "https://127.0.0.1/",
        ):
            with self.subTest(url=url), self.assertRaises(SafetyViolation):
                self.guard.check_url(url)

    def test_plain_http_is_refused(self) -> None:
        with self.assertRaises(SafetyViolation):
            self.guard.check_url(f"http://{SANDBOX_HOST}/orders")

    def test_case_and_trailing_dot_are_normalized(self) -> None:
        self.assertEqual(self.guard.check_url(f"https://{SANDBOX_HOST.upper()}./x"), SANDBOX_HOST)

    def test_empty_or_wildcard_allow_lists_are_refused(self) -> None:
        for hosts in (set(), {""}, {"*.fake-broker.test"}):
            with self.subTest(hosts=hosts), self.assertRaises(ValueError):
                HostGuard(hosts)

    def test_broker_client_requires_a_guarded_transport(self) -> None:
        network = InMemoryTransport()
        network.register(SANDBOX_HOST, FakeBroker())
        with self.assertRaises(SafetyViolation):
            BrokerClient(network, f"https://{SANDBOX_HOST}")  # type: ignore[arg-type]

    def test_broker_client_refuses_a_non_sandbox_base_url_at_construction(self) -> None:
        network = InMemoryTransport()
        network.register(OTHER_HOST, FakeBroker())
        with self.assertRaises(SafetyViolation):
            BrokerClient(self.guard.wrap(network), f"https://{OTHER_HOST}")
        self.assertEqual(network.requests, [])


class RequireEnvTests(unittest.TestCase):
    def test_matching_value_passes(self) -> None:
        require_env("BROKER_ENV", "sandbox", {"BROKER_ENV": "sandbox"})

    def test_missing_value_is_refused(self) -> None:
        with self.assertRaises(SafetyViolation):
            require_env("BROKER_ENV", "sandbox", {})

    def test_wrong_value_is_refused_without_echoing_it(self) -> None:
        with self.assertRaises(SafetyViolation) as ctx:
            require_env("BROKER_ENV", "sandbox", {"BROKER_ENV": "some-other-value"})
        self.assertNotIn("some-other-value", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
