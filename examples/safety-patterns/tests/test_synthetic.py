"""Tests for the synthetic price generator."""

from __future__ import annotations

import contextlib
import io
import math
import random
import statistics
import unittest

from safety_patterns import synthetic as sp


class RandomWalkTests(unittest.TestCase):
    def test_same_seed_gives_identical_series(self) -> None:
        self.assertEqual(sp.random_walk(300, seed=42), sp.random_walk(300, seed=42))

    def test_different_seeds_give_different_series(self) -> None:
        self.assertNotEqual(sp.random_walk(300, seed=1), sp.random_walk(300, seed=2))

    def test_length_start_and_positivity(self) -> None:
        prices = sp.random_walk(500, seed=3, start=50.0, daily_vol=0.05)
        self.assertEqual(len(prices), 500)
        self.assertEqual(prices[0], 50.0)
        self.assertTrue(all(p > 0 for p in prices))

    def test_zero_drift_log_returns_are_centered_noise(self) -> None:
        rets = sp.log_returns(sp.random_walk(20_000, seed=11, daily_vol=0.01))
        mean = statistics.fmean(rets)
        stdev = statistics.stdev(rets)
        standard_error = stdev / math.sqrt(len(rets))
        self.assertLess(abs(mean), 4 * standard_error)
        self.assertAlmostEqual(stdev, 0.01, delta=0.0005)

    def test_invalid_arguments_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            sp.random_walk(0, seed=1)
        with self.assertRaises(ValueError):
            sp.random_walk(10, seed=1, start=-1.0)


class HelperTests(unittest.TestCase):
    def test_return_helpers_have_one_fewer_value(self) -> None:
        prices = [100.0, 110.0, 99.0]
        self.assertEqual(len(sp.simple_returns(prices)), 2)
        self.assertAlmostEqual(sp.simple_returns(prices)[0], 0.10)
        self.assertAlmostEqual(sp.log_returns(prices)[0], math.log(1.1))

    def test_standard_normals_have_unit_scale(self) -> None:
        draws = sp.standard_normals(random.Random(5), 20_001)
        self.assertEqual(len(draws), 20_001)
        self.assertAlmostEqual(statistics.fmean(draws), 0.0, delta=0.05)
        self.assertAlmostEqual(statistics.pstdev(draws), 1.0, delta=0.03)

    def test_universe_is_deterministic_and_per_symbol(self) -> None:
        first = sp.universe(n_days=30, seed=9)
        again = sp.universe(n_days=30, seed=9)
        self.assertEqual(first, again)
        self.assertEqual(set(first), set(sp.SYNTHETIC_SYMBOLS))
        self.assertNotEqual(first["SYN-A"], first["SYN-B"])

    def test_cli_output_is_labeled_synthetic(self) -> None:
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            exit_code = sp.main(["--days", "3", "--seed", "1"])
        lines = buffer.getvalue().splitlines()
        self.assertEqual(exit_code, 0)
        self.assertIn("synthetic", lines[0])
        self.assertEqual(lines[1], "day,symbol,price")
        self.assertEqual(len(lines), 2 + 3 * len(sp.SYNTHETIC_SYMBOLS))


if __name__ == "__main__":
    unittest.main()
