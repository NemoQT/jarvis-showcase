from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from safety_patterns.run_control import ControlError, Controller, RunState


class ControllerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="control-test-")
        self.dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_no_state_file_means_stopped(self) -> None:
        ctl = Controller(self.dir)
        self.assertIs(ctl.state, RunState.STOPPED)
        self.assertFalse(ctl.entries_allowed())

    def test_corrupt_or_unexpected_state_means_stopped(self) -> None:
        ctl = Controller(self.dir)
        for content in ("{not json", '{"state": "TURBO"}', "[]", ""):
            with self.subTest(content=content):
                ctl.state_path.write_text(content, encoding="utf-8")
                self.assertIs(ctl.state, RunState.STOPPED)

    def test_start_and_stop_persist_across_restarts(self) -> None:
        Controller(self.dir).start()
        self.assertIs(Controller(self.dir).state, RunState.RUNNING)
        Controller(self.dir).stop()
        self.assertIs(Controller(self.dir).state, RunState.STOPPED)

    def test_emergency_lock_survives_restart_and_blocks_start(self) -> None:
        ctl = Controller(self.dir)
        ctl.start()
        report = ctl.emergency_stop("test", flatten=lambda: True)
        self.assertTrue(report.locked and report.flatten_confirmed)
        restarted = Controller(self.dir)
        self.assertTrue(restarted.is_locked())
        self.assertIs(restarted.state, RunState.STOPPED)
        with self.assertRaises(ControlError):
            restarted.start()

    def test_lock_wins_over_a_running_state_file(self) -> None:
        ctl = Controller(self.dir)
        ctl.start()
        ctl.lock_path.write_text("kill file from another process", encoding="utf-8")
        self.assertIs(ctl.state, RunState.STOPPED)
        self.assertFalse(ctl.entries_allowed())

    def test_lock_is_written_even_if_flattening_crashes(self) -> None:
        def broken_flatten() -> bool:
            raise ConnectionError("broker unreachable")

        report = Controller(self.dir).emergency_stop("test", flatten=broken_flatten)
        self.assertTrue(report.locked)
        self.assertFalse(report.flatten_confirmed)
        self.assertIn("ConnectionError", report.detail)
        self.assertTrue(Controller(self.dir).is_locked())

    def test_unconfirmed_flatten_is_not_reported_as_success(self) -> None:
        report = Controller(self.dir).emergency_stop("test", flatten=lambda: None)  # type: ignore[arg-type, return-value]
        self.assertFalse(report.flatten_confirmed)
        self.assertIn("NOT confirmed", report.detail)

    def test_reset_needs_phrase_flat_and_reconciled(self) -> None:
        ctl = Controller(self.dir)
        ctl.emergency_stop("test")
        for phrase, flat, reconciled in (("reset", True, True), ("RESET", False, True), ("RESET", True, False)):
            with self.subTest(phrase=phrase, flat=flat, reconciled=reconciled):
                with self.assertRaises(ControlError):
                    ctl.reset(phrase, flat=flat, reconciled=reconciled)
                self.assertTrue(ctl.is_locked())

    def test_reset_clears_the_lock_but_never_restarts(self) -> None:
        ctl = Controller(self.dir)
        ctl.start()
        ctl.emergency_stop("test")
        ctl.reset("RESET", flat=True, reconciled=True)
        self.assertFalse(ctl.is_locked())
        self.assertIs(ctl.state, RunState.STOPPED)


if __name__ == "__main__":
    unittest.main()
