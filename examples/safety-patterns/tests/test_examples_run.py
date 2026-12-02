"""The two scripts run end to end and say what they are."""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

import analytics_demo
from safety_patterns.ledgers import EvidenceKind

ROOT = Path(__file__).resolve().parent.parent


def run(*args: str) -> str:
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    proc = subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True, timeout=120, env=env)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr)
    return proc.stdout


class ScriptTests(unittest.TestCase):
    def test_demo_walks_through_all_seven_patterns(self) -> None:
        out = run("demo.py")
        for heading in (
            "1. Sandbox-only host guard",
            "2. Order state machine",
            "3. Risk limits that can only tighten",
            "4. Stop/lock controller",
            "5. Readiness checks",
            "6. Evidence ledgers",
            "7. False-discovery-rate control",
        ):
            self.assertIn(heading, out)
        self.assertIn("Benjamini-Hochberg at q = 0.05: 0 discoveries", out)
        self.assertIn("orders the broker actually received: 2 (no duplicate)", out)
        self.assertNotIn(str(Path.home()), out, "the demo must not print local paths")

    def test_analytics_demo_is_labeled_synthetic_and_refuses_to_mix(self) -> None:
        out = run("analytics_demo.py")
        self.assertTrue(out.startswith("SYNTHETIC DATA ONLY"))
        self.assertIn("refused: cannot combine", out)
        self.assertNotIn("$", out)

    def test_synthetic_generator_cli(self) -> None:
        out = run("-m", "safety_patterns.synthetic", "--days", "2")
        self.assertIn("not market data", out.splitlines()[0])


class AnalyticsTests(unittest.TestCase):
    def test_max_drawdown_of_running_sum(self) -> None:
        self.assertAlmostEqual(analytics_demo.max_drawdown([1.0, 2.0, -4.0, 1.0, -1.0, 5.0]), 4.0)
        self.assertEqual(analytics_demo.max_drawdown([1.0, 1.0]), 0.0)

    def test_describe_known_values(self) -> None:
        stats = analytics_demo.describe([0.01, -0.01, 0.02])
        self.assertEqual(stats["trades"], 3)
        self.assertAlmostEqual(stats["mean_bps"], 2000 / 30)
        self.assertAlmostEqual(stats["share_positive"], 2 / 3)
        self.assertAlmostEqual(stats["max_drawdown_bps"], 100.0)

    def test_toy_ledgers_are_deterministic_and_single_kind(self) -> None:
        a = analytics_demo.toy_ledger(EvidenceKind.SHADOW, seed=5, n_trades=20)
        b = analytics_demo.toy_ledger(EvidenceKind.SHADOW, seed=5, n_trades=20)
        self.assertEqual(a.returns(), b.returns())
        self.assertTrue(all(t.kind is EvidenceKind.SHADOW for t in a.trades()))


if __name__ == "__main__":
    unittest.main()
