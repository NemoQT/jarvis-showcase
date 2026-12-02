from __future__ import annotations

import dataclasses
import unittest

from safety_patterns.risk_limits import (
    LimitLooseningRefused,
    PortfolioView,
    ProposedOrder,
    RiskLimitChecker,
    RiskLimits,
)

# Illustrative values only.
LIMITS = RiskLimits(
    max_position_fraction=0.20,
    max_gross_exposure_fraction=0.60,
    max_daily_loss_fraction=0.03,
    max_weekly_loss_fraction=0.06,
    max_orders_per_day=10,
)


def portfolio(**overrides) -> PortfolioView:
    base = dict(equity=10_000.0, settled_cash=8_000.0, positions={"SYN-B": 30}, prices={"SYN-B": 50.0})
    base.update(overrides)
    return PortfolioView(**base)


class CheckTests(unittest.TestCase):
    def setUp(self) -> None:
        self.checker = RiskLimitChecker(LIMITS)

    def test_order_within_limits_is_allowed(self) -> None:
        decision = self.checker.check(ProposedOrder("SYN-A", "buy", 10, 100.0), portfolio())
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.reasons, ())

    def test_every_violated_limit_is_reported(self) -> None:
        decision = self.checker.check(ProposedOrder("SYN-A", "buy", 90, 100.0), portfolio())
        self.assertFalse(decision.allowed)
        text = " | ".join(decision.reasons)
        self.assertEqual(len(decision.reasons), 3, text)
        self.assertIn("position", text)
        self.assertIn("gross exposure", text)
        self.assertIn("settled cash", text)

    def test_short_selling_is_refused_by_default(self) -> None:
        decision = self.checker.check(ProposedOrder("SYN-B", "sell", 40, 50.0), portfolio())
        self.assertFalse(decision.allowed)
        self.assertIn("short positions are not allowed", decision.reasons)

    def test_buy_larger_than_settled_cash_is_refused(self) -> None:
        decision = self.checker.check(ProposedOrder("SYN-A", "buy", 15, 100.0), portfolio(settled_cash=1_000.0))
        self.assertFalse(decision.allowed)
        self.assertTrue(any("settled cash" in r for r in decision.reasons))

    def test_daily_order_count_limit(self) -> None:
        decision = self.checker.check(ProposedOrder("SYN-A", "buy", 1, 100.0), portfolio(orders_today=10))
        self.assertFalse(decision.allowed)

    def test_daily_breaker_blocks_entries_but_not_exits(self) -> None:
        pf = portfolio(realized_pnl_today=-300.0)  # 3 % of equity: at the illustrative limit
        entry = self.checker.check(ProposedOrder("SYN-A", "buy", 1, 100.0), pf)
        exit_ = self.checker.check(ProposedOrder("SYN-B", "sell", 30, 50.0), pf)
        self.assertFalse(entry.allowed)
        self.assertTrue(any("daily loss" in r for r in entry.reasons))
        self.assertTrue(exit_.allowed)
        self.assertTrue(exit_.risk_reducing)

    def test_weekly_breaker_trips_independently(self) -> None:
        pf = portfolio(realized_pnl_today=-10.0, realized_pnl_week=-600.0)
        self.assertEqual(len(self.checker.tripped_breakers(pf)), 1)
        self.assertIn("weekly", self.checker.tripped_breakers(pf)[0])

    def test_a_sell_that_flips_to_short_is_not_treated_as_an_exit(self) -> None:
        decision = self.checker.check(ProposedOrder("SYN-B", "sell", 31, 50.0), portfolio(realized_pnl_today=-500.0))
        self.assertFalse(decision.risk_reducing)
        self.assertFalse(decision.allowed)


class UpdateTests(unittest.TestCase):
    def test_tightening_is_accepted_and_logged(self) -> None:
        checker = RiskLimitChecker(LIMITS)
        tighter = dataclasses.replace(LIMITS, max_position_fraction=0.10, max_orders_per_day=5)
        entry = checker.update(tighter, requested_by="operator")
        self.assertTrue(entry.accepted)
        self.assertEqual(checker.limits, tighter)
        self.assertEqual(len(checker.change_log), 1)

    def test_loosening_is_refused_and_still_logged(self) -> None:
        checker = RiskLimitChecker(LIMITS)
        with self.assertRaises(LimitLooseningRefused):
            checker.update(dataclasses.replace(LIMITS, max_daily_loss_fraction=0.05), requested_by="operator")
        self.assertEqual(checker.limits, LIMITS)
        self.assertEqual([c.accepted for c in checker.change_log], [False])

    def test_mixed_change_is_refused_as_a_whole(self) -> None:
        checker = RiskLimitChecker(LIMITS)
        mixed = dataclasses.replace(LIMITS, max_position_fraction=0.10, max_gross_exposure_fraction=0.90)
        with self.assertRaises(LimitLooseningRefused) as ctx:
            checker.update(mixed, requested_by="operator")
        self.assertIn("max_gross_exposure_fraction", str(ctx.exception))
        self.assertEqual(checker.limits, LIMITS)

    def test_enabling_short_selling_counts_as_loosening(self) -> None:
        self.assertEqual(LIMITS.looser_fields(dataclasses.replace(LIMITS, allow_short=True)), ["allow_short"])

    def test_after_tightening_the_old_values_are_out_of_reach(self) -> None:
        checker = RiskLimitChecker(LIMITS)
        checker.update(dataclasses.replace(LIMITS, max_position_fraction=0.10), requested_by="operator")
        with self.assertRaises(LimitLooseningRefused):
            checker.update(LIMITS, requested_by="operator")

    def test_nonsense_limits_are_refused_at_construction(self) -> None:
        for bad in (dict(max_position_fraction=0.0), dict(max_daily_loss_fraction=1.5), dict(max_orders_per_day=-1)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                dataclasses.replace(LIMITS, **bad)


if __name__ == "__main__":
    unittest.main()
