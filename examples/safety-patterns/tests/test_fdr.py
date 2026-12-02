from __future__ import annotations

import random
import unittest

from safety_patterns import fdr, synthetic

# Classic ten-test example: five raw p-values are below 0.05, only two survive BH at q = 0.05.
P_VALUES = [0.205, 0.001, 0.039, 0.212, 0.008, 0.041, 0.216, 0.060, 0.042, 0.074]
EXPECTED_ADJUSTED = [0.216, 0.01, 0.084, 0.216, 0.04, 0.084, 0.216, 0.1, 0.084, 0.10571428571428572]


def noise(rng: random.Random, n: int, mean: float = 0.0, sd: float = 0.01) -> list[float]:
    return [mean + sd * z for z in synthetic.standard_normals(rng, n)]


class BenjaminiHochbergTests(unittest.TestCase):
    def test_known_answer_adjusted_p_values(self) -> None:
        for got, want in zip(fdr.bh_adjusted(P_VALUES), EXPECTED_ADJUSTED):
            self.assertAlmostEqual(got, want)

    def test_known_answer_rejections_keep_input_order(self) -> None:
        rejected = fdr.benjamini_hochberg(P_VALUES, q=0.05)
        self.assertEqual([i for i, r in enumerate(rejected) if r], [1, 4])
        self.assertEqual(sum(p < 0.05 for p in P_VALUES), 5)

    def test_adjusted_values_are_bounded_and_order_preserving(self) -> None:
        rng = random.Random(3)
        ps = [rng.random() for _ in range(500)]
        adjusted = fdr.bh_adjusted(ps)
        self.assertTrue(all(p <= a <= 1.0 for p, a in zip(ps, adjusted)))
        ranked = sorted(zip(ps, adjusted))
        self.assertTrue(all(a1 <= a2 for (_, a1), (_, a2) in zip(ranked, ranked[1:])))

    def test_invalid_inputs_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            fdr.benjamini_hochberg([0.1], q=0.0)
        with self.assertRaises(ValueError):
            fdr.bh_adjusted([1.2])


class NoiseSearchTests(unittest.TestCase):
    def test_nothing_survives_on_pure_noise(self) -> None:
        market = synthetic.log_returns(synthetic.random_walk(501, seed=2026))
        result = fdr.evaluate_search(fdr.toy_random_strategies(market, 400, seed=7))
        self.assertEqual(result.bh_discoveries, 0)
        self.assertGreater(result.raw_hits, 0, "an uncorrected filter should 'find' winners in noise")

    def test_uncorrected_hits_are_near_the_chance_rate(self) -> None:
        rng = random.Random(11)
        result = fdr.evaluate_search([noise(rng, 250) for _ in range(1000)])
        self.assertGreater(result.raw_hits, 25)  # expected about 50 (5 % of 1,000)
        self.assertLess(result.raw_hits, 80)

    def test_searches_on_noise_rarely_produce_any_discovery(self) -> None:
        searches_with_a_discovery = 0
        for seed in range(30):
            rng = random.Random(1000 + seed)
            result = fdr.evaluate_search([noise(rng, 200) for _ in range(100)])
            searches_with_a_discovery += result.bh_discoveries > 0
        # Under the global null BH bounds this probability by q (5 %): expect about 1.5 of 30.
        self.assertLessEqual(searches_with_a_discovery, 5)

    def test_a_strong_planted_effect_is_found(self) -> None:
        rng = random.Random(5)
        series = [noise(rng, 500) for _ in range(95)] + [noise(rng, 500, mean=0.003) for _ in range(5)]
        rejected = fdr.benjamini_hochberg([fdr.mean_zero_test(s)[1] for s in series])
        self.assertEqual([i for i, r in enumerate(rejected) if r], [95, 96, 97, 98, 99])

    def test_mean_zero_test_edge_cases(self) -> None:
        self.assertEqual(fdr.mean_zero_test([0.0, 0.0, 0.0]), (0.0, 1.0))
        with self.assertRaises(ValueError):
            fdr.mean_zero_test([0.1])
        self.assertAlmostEqual(fdr.two_sided_normal_p(1.959963984540054), 0.05, places=9)


if __name__ == "__main__":
    unittest.main()
