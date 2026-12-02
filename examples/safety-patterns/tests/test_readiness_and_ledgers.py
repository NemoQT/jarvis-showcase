from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from safety_patterns.ledgers import EvidenceKind, Ledger, MixedEvidenceError, TradeRecord, combine
from safety_patterns.readiness import CheckResult, ReadinessRegistry, SourceHashCheck


class ReadinessTests(unittest.TestCase):
    def test_all_checks_passing_means_ready(self) -> None:
        registry = ReadinessRegistry()
        registry.register("a", "first", lambda: True)
        registry.register("b", "second", lambda: CheckResult.ok("fine"))
        report = registry.evaluate()
        self.assertTrue(report.ready)
        self.assertTrue(report.summary().endswith("READY"))

    def test_one_failure_blocks_and_is_explained(self) -> None:
        registry = ReadinessRegistry()
        registry.register("a", "first", lambda: True)
        registry.register("b", "second", lambda: CheckResult.fail("broker round trip not verified"))
        report = registry.evaluate()
        self.assertFalse(report.ready)
        self.assertEqual([f.name for f in report.failures], ["b"])
        self.assertIn("broker round trip not verified", report.summary())

    def test_a_crashing_check_counts_as_failed(self) -> None:
        registry = ReadinessRegistry()
        registry.register("boom", "raises", lambda: {}["missing"])
        report = registry.evaluate()
        self.assertFalse(report.ready)
        self.assertIn("KeyError", report.failures[0].detail)

    def test_a_check_returning_the_wrong_type_fails(self) -> None:
        registry = ReadinessRegistry()
        registry.register("odd", "returns a string", lambda: "yes")  # type: ignore[arg-type, return-value]
        self.assertFalse(registry.evaluate().ready)

    def test_empty_registry_is_not_ready(self) -> None:
        report = ReadinessRegistry().evaluate()
        self.assertFalse(report.ready)
        self.assertIn("no checks registered", report.summary())

    def test_duplicate_names_are_refused(self) -> None:
        registry = ReadinessRegistry()
        registry.register("a", "first", lambda: True)
        with self.assertRaises(ValueError):
            registry.register("a", "shadowing attempt", lambda: True)


class SourceHashCheckTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="hash-test-")
        self.file = Path(self._tmp.name) / "critical_path.py"
        self.file.write_text("VERSION = 1\n", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_unvalidated_code_fails(self) -> None:
        self.assertFalse(SourceHashCheck([self.file])().passed)

    def test_any_edit_invalidates_the_validation(self) -> None:
        check = SourceHashCheck([self.file])
        check.pin()
        self.assertTrue(check().passed)
        self.file.write_text("VERSION = 2\n", encoding="utf-8")
        result = check()
        self.assertFalse(result.passed)
        self.assertIn("critical_path.py", result.detail)

    def test_deleted_file_invalidates_the_validation(self) -> None:
        check = SourceHashCheck([self.file])
        check.pin()
        self.file.unlink()
        self.assertFalse(check().passed)


def trade(kind: EvidenceKind, exit_price: float = 101.0) -> TradeRecord:
    return TradeRecord(kind, "SYN-A", 10, 100.0, exit_price)


class LedgerTests(unittest.TestCase):
    def test_matching_trade_is_recorded(self) -> None:
        ledger = Ledger(EvidenceKind.SHADOW)
        ledger.record(trade(EvidenceKind.SHADOW))
        self.assertEqual(len(ledger), 1)
        self.assertAlmostEqual(ledger.returns()[0], 0.01)

    def test_trade_of_another_kind_is_refused(self) -> None:
        ledger = Ledger(EvidenceKind.BACKTEST)
        for kind in (EvidenceKind.SHADOW, EvidenceKind.PAPER):
            with self.subTest(kind=kind), self.assertRaises(MixedEvidenceError):
                ledger.record(trade(kind))
        self.assertEqual(len(ledger), 0)

    def test_same_kind_ledgers_merge(self) -> None:
        a, b = Ledger(EvidenceKind.PAPER), Ledger(EvidenceKind.PAPER)
        a.record(trade(EvidenceKind.PAPER))
        b.record(trade(EvidenceKind.PAPER, 99.0))
        self.assertEqual(len(a + b), 2)

    def test_different_kinds_never_merge(self) -> None:
        ledgers = [Ledger(kind) for kind in EvidenceKind]
        with self.assertRaises(MixedEvidenceError):
            combine(ledgers)
        with self.assertRaises(MixedEvidenceError):
            _ = ledgers[0] + ledgers[2]

    def test_different_data_labels_never_merge(self) -> None:
        with self.assertRaises(MixedEvidenceError):
            Ledger(EvidenceKind.BACKTEST, data_label="synthetic").merge(
                Ledger(EvidenceKind.BACKTEST, data_label="other source")
            )

    def test_summary_carries_kind_and_label(self) -> None:
        ledger = Ledger(EvidenceKind.BACKTEST)
        ledger.record(trade(EvidenceKind.BACKTEST))
        summary = ledger.summary()
        self.assertEqual(summary["kind"], "BACKTEST")
        self.assertEqual(summary["label"], "BACKTEST (synthetic)")


if __name__ == "__main__":
    unittest.main()
