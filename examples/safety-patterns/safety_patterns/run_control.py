"""Pattern 4: a stop/lock controller that defaults to stopped.

- The run state lives in a small JSON file. If the file is missing,
  unreadable or corrupt, the state is STOPPED. Nothing starts by accident
  after a crash, a reboot or a bad write.
- An emergency stop needs no credentials. It writes the lock file *first*,
  so the system stays locked even if the process dies while flattening.
- The lock file is re-read on every check, so another process (an operator
  script, for example) can create it as a kill file and it takes effect at
  the next check.
- The lock always wins over the stored run state.
- Reset requires a typed confirmation phrase *and* evidence that positions
  are flat and orders reconciled. Reset never restarts anything.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path


class RunState(str, Enum):
    STOPPED = "STOPPED"
    RUNNING = "RUNNING"


class ControlError(RuntimeError):
    """The requested control action is refused."""


@dataclass(frozen=True)
class EmergencyReport:
    locked: bool
    flatten_confirmed: bool
    detail: str


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)  # atomic on the same file system


class Controller:
    STATE_FILE = "control_state.json"
    LOCK_FILE = "EMERGENCY_LOCK"
    RESET_PHRASE = "RESET"

    def __init__(self, state_dir: str | os.PathLike[str]) -> None:
        self._dir = Path(state_dir)
        self._dir.mkdir(parents=True, exist_ok=True)

    @property
    def state_path(self) -> Path:
        return self._dir / self.STATE_FILE

    @property
    def lock_path(self) -> Path:
        return self._dir / self.LOCK_FILE

    def is_locked(self) -> bool:
        return self.lock_path.exists()

    @property
    def state(self) -> RunState:
        if self.is_locked():
            return RunState.STOPPED
        try:
            return RunState(json.loads(self.state_path.read_text(encoding="utf-8"))["state"])
        except (OSError, ValueError, KeyError, TypeError):
            return RunState.STOPPED  # missing or damaged state fails closed

    def entries_allowed(self) -> bool:
        return self.state is RunState.RUNNING

    def start(self) -> None:
        if self.is_locked():
            raise ControlError("emergency lock is engaged; reset it before starting")
        self._write_state(RunState.RUNNING)

    def stop(self) -> None:
        self._write_state(RunState.STOPPED)

    def emergency_stop(self, reason: str, flatten: Callable[[], bool] | None = None) -> EmergencyReport:
        """Lock first, then try to flatten. Success is reported only if confirmed."""
        engaged_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        _atomic_write(self.lock_path, json.dumps({"reason": reason, "engaged_at": engaged_at}))
        self._write_state(RunState.STOPPED)
        if flatten is None:
            return EmergencyReport(True, False, "locked; no flatten action supplied")
        try:
            confirmed = flatten() is True
        except Exception as exc:  # report, never swallow silently
            return EmergencyReport(True, False, f"locked; flatten raised {type(exc).__name__}: {exc}")
        detail = "locked; flat confirmed" if confirmed else "locked; flat NOT confirmed, check manually"
        return EmergencyReport(True, confirmed, detail)

    def reset(self, confirmation: str, *, flat: bool, reconciled: bool) -> None:
        problems = []
        if confirmation != self.RESET_PHRASE:
            problems.append(f"type {self.RESET_PHRASE} to confirm")
        if not flat:
            problems.append("positions are not flat")
        if not reconciled:
            problems.append("orders are not reconciled")
        if problems:
            raise ControlError("reset refused: " + "; ".join(problems))
        self.lock_path.unlink(missing_ok=True)
        self._write_state(RunState.STOPPED)  # reset never restarts anything

    def _write_state(self, state: RunState) -> None:
        _atomic_write(self.state_path, json.dumps({"state": state.value}))
