from __future__ import annotations

import random
import unittest

from safety_patterns.fake_broker import FakeBroker, FillEvent, Outcome, sandbox_client
from safety_patterns.orders import (
    ALLOWED_TRANSITIONS,
    TERMINAL,
    IllegalTransition,
    OrderBook,
    OrderState,
    transitions,
)

S = OrderState


def make_book(**broker_kwargs) -> tuple[OrderBook, FakeBroker]:
    broker = FakeBroker(**broker_kwargs)
    client, _ = sandbox_client(broker)
    return OrderBook(client), broker


class LifecycleTests(unittest.TestCase):
    def test_intent_is_recorded_before_any_broker_call(self) -> None:
        book, broker = make_book()
        order = book.create_intent("SYN-A", "buy", 10, 100.0)
        self.assertIs(order.state, S.INTENT)
        self.assertEqual(broker.place_requests_received, 0)
        self.assertIs(book.get(order.client_id), order)

    def test_accepted_order_is_acknowledged(self) -> None:
        book, _ = make_book()
        order = book.submit(book.create_intent("SYN-A", "buy", 10, 100.0).client_id)
        self.assertIs(order.state, S.ACKNOWLEDGED)
        self.assertEqual(order.history, [S.INTENT, S.SUBMITTED, S.ACKNOWLEDGED])

    def test_partial_then_full_fills_track_quantity_and_average_price(self) -> None:
        book, broker = make_book(max_fill_per_match=6)
        order = book.submit(book.create_intent("SYN-A", "buy", 10, 100.0).client_id)
        for price in (99.0, 98.0):
            for event in broker.match("SYN-A", price):
                book.on_fill(event)
        self.assertIs(order.state, S.FILLED)
        self.assertEqual(order.filled_qty, 10)
        self.assertAlmostEqual(order.avg_fill_price, (6 * 99.0 + 4 * 98.0) / 10)
        self.assertIn(S.PARTIALLY_FILLED, order.history)

    def test_overfill_is_refused(self) -> None:
        book, _ = make_book()
        order = book.submit(book.create_intent("SYN-A", "buy", 10, 100.0).client_id)
        with self.assertRaises(ValueError):
            book.on_fill(FillEvent(order.client_id, 11, 99.0))
        self.assertEqual(order.filled_qty, 0)

    def test_rejected_order_is_terminal(self) -> None:
        book, broker = make_book()
        broker.script(Outcome.REJECT)
        order = book.submit(book.create_intent("SYN-A", "buy", 10, 100.0).client_id)
        self.assertIs(order.state, S.REJECTED)
        with self.assertRaises(IllegalTransition):
            book.submit(order.client_id)

    def test_invalid_intents_are_refused(self) -> None:
        book, _ = make_book()
        for args in (("SYN-A", "hold", 1, 1.0), ("SYN-A", "buy", 0, 1.0), ("SYN-A", "buy", 1, 0.0)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                book.create_intent(*args)


class AmbiguityTests(unittest.TestCase):
    def test_timeout_makes_the_order_unknown_and_resend_is_refused(self) -> None:
        book, broker = make_book()
        broker.script(Outcome.LOST_RESPONSE)
        order = book.submit(book.create_intent("SYN-A", "buy", 10, 100.0).client_id)
        self.assertIs(order.state, S.UNKNOWN)
        with self.assertRaises(IllegalTransition):
            book.submit(order.client_id)
        with self.assertRaises(IllegalTransition):
            book.cancel(order.client_id)
        self.assertEqual(broker.place_requests_received, 1)

    def test_reconcile_adopts_what_the_broker_actually_did(self) -> None:
        book, broker = make_book()
        broker.script(Outcome.LOST_RESPONSE)
        order = book.submit(book.create_intent("SYN-A", "buy", 10, 100.0).client_id)
        broker.match("SYN-A", 99.5)  # filled at the broker while the client could not see it
        self.assertEqual(book.reconcile(), [order])
        self.assertIs(order.state, S.FILLED)
        self.assertEqual(order.filled_qty, 10)
        self.assertAlmostEqual(order.avg_fill_price, 99.5)

    def test_order_absent_from_a_complete_listing_becomes_not_placed(self) -> None:
        book, broker = make_book()
        broker.script(Outcome.LOST_REQUEST)
        order = book.submit(book.create_intent("SYN-A", "buy", 10, 100.0).client_id)
        self.assertIs(order.state, S.UNKNOWN)
        book.reconcile()
        self.assertIs(order.state, S.NOT_PLACED)
        self.assertEqual(broker.place_requests_received, 0)

    def test_order_absent_from_a_partial_listing_stays_unknown(self) -> None:
        class PartialListing:
            def place(self, *args):
                raise AssertionError("not used")

            def cancel(self, client_id):
                raise AssertionError("not used")

            def list_orders(self):
                return {"orders": [], "complete": False}

        book = OrderBook(PartialListing())
        order = book.create_intent("SYN-A", "buy", 1, 1.0)
        order.state, order.history = S.UNKNOWN, [S.INTENT, S.SUBMITTED, S.UNKNOWN]
        book.reconcile()
        self.assertIs(order.state, S.UNKNOWN)

    def test_broker_refuses_a_reused_client_id(self) -> None:
        broker = FakeBroker()
        client, _ = sandbox_client(broker)
        client.place("dup-1", "SYN-A", "buy", 1, 10.0)
        reply = client.place("dup-1", "SYN-A", "buy", 1, 10.0)
        self.assertEqual(reply["status"], "duplicate_refused")
        self.assertEqual(broker.order("dup-1").qty, 1)

    def test_cancel_books_fills_that_happened_first(self) -> None:
        book, broker = make_book(max_fill_per_match=3)
        order = book.submit(book.create_intent("SYN-A", "buy", 10, 100.0).client_id)
        broker.match("SYN-A", 99.0)  # fill event not delivered to the book
        book.cancel(order.client_id)
        self.assertIs(order.state, S.CANCELLED)
        self.assertEqual(order.filled_qty, 3)


class TransitionPropertyTests(unittest.TestCase):
    """Random operation sequences against a misbehaving broker keep every invariant."""

    def test_random_sequences_respect_invariants(self) -> None:
        outcomes = list(Outcome)
        for seed in range(40):
            rng = random.Random(seed)
            book, broker = make_book(max_fill_per_match=rng.choice([None, 1, 3]))
            for _ in range(60):
                op = rng.random()
                if op < 0.35:
                    broker.script(outcomes[int(rng.random() * len(outcomes))])
                    intent = book.create_intent("SYN-A", "buy" if rng.random() < 0.5 else "sell", 1 + int(rng.random() * 9), 100.0)
                    book.submit(intent.client_id)
                elif op < 0.7:
                    for event in broker.match("SYN-A", 95.0 + rng.random() * 10):
                        if book.get(event.client_id).state in (S.ACKNOWLEDGED, S.PARTIALLY_FILLED):
                            book.on_fill(event)
                elif op < 0.85:
                    open_orders = [o for o in book.orders() if o.state in (S.ACKNOWLEDGED, S.PARTIALLY_FILLED)]
                    if open_orders:
                        book.cancel(open_orders[int(rng.random() * len(open_orders))].client_id)
                else:
                    book.reconcile()
                self._check_invariants(book, broker, seed)
            book.reconcile()  # the fake broker's listing is complete
            self.assertEqual(book.unknown_orders(), [], f"seed {seed}")
            for order in book.orders():
                remote = broker.order(order.client_id)
                if remote is not None:
                    self.assertEqual(order.filled_qty, remote.filled_qty, f"seed {seed} {order.client_id}")

    def _check_invariants(self, book: OrderBook, broker: FakeBroker, seed: int) -> None:
        submitted = 0
        for order in book.orders():
            self.assertLessEqual(order.filled_qty, order.qty, f"seed {seed}")
            for before, after in transitions(order.history):
                self.assertIn(after, ALLOWED_TRANSITIONS[before], f"seed {seed}: {before} -> {after}")
            for index, state in enumerate(order.history[:-1]):
                self.assertNotIn(state, TERMINAL, f"seed {seed}: left terminal state {state}")
            submitted += order.history.count(S.SUBMITTED)
            self.assertLessEqual(order.history.count(S.SUBMITTED), 1, f"seed {seed}: resent")
        self.assertLessEqual(broker.place_requests_received, submitted, f"seed {seed}")


if __name__ == "__main__":
    unittest.main()
