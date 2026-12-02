"""Proof that the examples cannot reach a network and need no third-party packages.

Three independent checks:
1. Static: no source file imports a network-capable module, and every
   import is either the standard library or this package.
2. Runtime: both demos run in a fresh interpreter whose audit hook raises on
   any socket, HTTP, URL-open or mail event; afterwards no network-capable
   module has even been loaded.
3. The same runtime check reports any attempt to import such a module.
"""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = sorted((ROOT / "safety_patterns").glob("*.py")) + [ROOT / "demo.py", ROOT / "analytics_demo.py"]
LOCAL_MODULES = {"safety_patterns"}
NETWORK_MODULES = {
    "socket", "ssl", "socketserver", "asyncio", "selectors", "http", "urllib.request", "urllib.error",
    "ftplib", "smtplib", "poplib", "imaplib", "nntplib", "telnetlib", "xmlrpc", "webbrowser",
    "requests", "httpx", "aiohttp", "urllib3", "websocket", "websockets", "grpc",
}


def _is_network(module: str) -> bool:
    return any(module == m or module.startswith(m + ".") for m in NETWORK_MODULES)


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.add(node.module)
            found.update(f"{node.module}.{alias.name}" for alias in node.names)
    return found


CHILD = r"""
import contextlib, io, json, runpy, sys
NETWORK = set(json.loads(sys.argv[1]))
def is_network(name):
    return any(name == m or name.startswith(m + ".") for m in NETWORK)
blocked, import_attempts = [], []
def hook(event, args):
    if event == "import" and args and isinstance(args[0], str) and is_network(args[0]):
        import_attempts.append(args[0])
    if event.startswith(("socket.", "http.client.", "urllib.Request", "ftplib.", "smtplib.",
                         "imaplib.", "poplib.", "nntplib.", "telnetlib.", "webbrowser.")):
        blocked.append(event)
        raise RuntimeError("network access attempted: " + event)
sys.addaudithook(hook)
for script in sys.argv[2:]:
    with contextlib.redirect_stdout(io.StringIO()):
        try:
            runpy.run_path(script, run_name="__main__")
        except SystemExit as exc:
            if exc.code not in (0, None):
                raise
loaded = sorted(m for m in sys.modules if is_network(m))
print(json.dumps({"blocked": blocked, "import_attempts": import_attempts, "loaded": loaded}))
"""


class NoNetworkTests(unittest.TestCase):
    def test_no_source_file_imports_a_network_module(self) -> None:
        for path in SOURCES:
            with self.subTest(file=path.name):
                bad = sorted(m for m in imported_modules(path) if _is_network(m))
                self.assertEqual(bad, [], f"{path.name} imports {bad}")

    def test_every_import_is_standard_library_or_local(self) -> None:
        stdlib = set(sys.stdlib_module_names)
        for path in SOURCES:
            with self.subTest(file=path.name):
                tops = {m.split(".")[0] for m in imported_modules(path)}
                third_party = sorted(tops - stdlib - LOCAL_MODULES)
                self.assertEqual(third_party, [], f"{path.name} needs {third_party}")

    def test_demos_run_with_every_network_event_blocked(self) -> None:
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        proc = subprocess.run(
            [sys.executable, "-c", CHILD, json.dumps(sorted(NETWORK_MODULES)),
             str(ROOT / "demo.py"), str(ROOT / "analytics_demo.py")],
            cwd=ROOT, capture_output=True, text=True, timeout=120, env=env,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(report["blocked"], [], "a network event was attempted")
        self.assertEqual(report["import_attempts"], [], "a network module import was attempted")
        self.assertEqual(report["loaded"], [], "a network module was loaded")


if __name__ == "__main__":
    unittest.main()
