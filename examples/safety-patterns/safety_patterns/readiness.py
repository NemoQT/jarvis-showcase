"""Pattern 5: a readiness-check registry.

A system is ready only when every named check passes. The report says which
checks failed and why. The registry fails closed:

- a check that raises an exception counts as failed;
- an empty registry is not ready;
- duplicate names are refused, so one check cannot shadow another.

``SourceHashCheck`` shows one useful kind of check: it pins SHA-256 digests
of the files that implement a critical path at validation time. Any later
edit to those files invalidates the validation until it is run again.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CheckResult:
    passed: bool
    detail: str = ""

    @classmethod
    def ok(cls, detail: str = "") -> CheckResult:
        return cls(True, detail)

    @classmethod
    def fail(cls, detail: str) -> CheckResult:
        return cls(False, detail)


@dataclass(frozen=True)
class CheckOutcome:
    name: str
    description: str
    passed: bool
    detail: str


@dataclass(frozen=True)
class ReadinessReport:
    outcomes: tuple[CheckOutcome, ...]

    @property
    def ready(self) -> bool:
        return bool(self.outcomes) and all(o.passed for o in self.outcomes)

    @property
    def failures(self) -> list[CheckOutcome]:
        return [o for o in self.outcomes if not o.passed]

    def summary(self) -> str:
        if not self.outcomes:
            return "NOT READY: no checks registered"
        lines = [
            f"[{'PASS' if o.passed else 'FAIL'}] {o.name}: {o.detail or o.description}"
            for o in self.outcomes
        ]
        failed = len(self.failures)
        verdict = "READY" if self.ready else f"NOT READY: {failed} of {len(self.outcomes)} checks failed"
        return "\n".join(lines + [verdict])


Check = Callable[[], "CheckResult | bool"]


class ReadinessRegistry:
    def __init__(self) -> None:
        self._checks: dict[str, tuple[str, Check]] = {}

    def register(self, name: str, description: str, check: Check) -> None:
        if not name:
            raise ValueError("a check needs a name")
        if name in self._checks:
            raise ValueError(f"a check named {name!r} is already registered")
        self._checks[name] = (description, check)

    def evaluate(self) -> ReadinessReport:
        outcomes = []
        for name, (description, check) in self._checks.items():
            try:
                result = check()
                if isinstance(result, bool):
                    result = CheckResult(result)
                if not isinstance(result, CheckResult):
                    result = CheckResult.fail(f"check returned {type(result).__name__}, not a result")
            except Exception as exc:  # a crashing check is a failing check
                result = CheckResult.fail(f"check raised {type(exc).__name__}: {exc}")
            outcomes.append(CheckOutcome(name, description, result.passed, result.detail))
        return ReadinessReport(tuple(outcomes))


class SourceHashCheck:
    """Validation pinned to file contents. Call ``pin()`` after validating."""

    def __init__(self, paths: Iterable[str | os.PathLike[str]]) -> None:
        self._paths = sorted(Path(p) for p in paths)
        if not self._paths:
            raise ValueError("pin at least one file")
        self._pinned: dict[Path, str] | None = None

    def _digests(self) -> dict[Path, str]:
        digests = {}
        for path in self._paths:
            try:
                digests[path] = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError:
                digests[path] = "MISSING"
        return digests

    def pin(self) -> None:
        self._pinned = self._digests()

    def __call__(self) -> CheckResult:
        if self._pinned is None:
            return CheckResult.fail("never validated")
        current = self._digests()
        changed = [p.name for p in self._paths if current[p] != self._pinned[p]]
        if changed:
            return CheckResult.fail(f"changed since validation: {', '.join(changed)}; validate again")
        return CheckResult.ok(f"{len(self._paths)} file(s) unchanged since validation")
