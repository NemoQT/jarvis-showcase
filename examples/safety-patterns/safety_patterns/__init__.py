"""Generic safety patterns for automated market-research software.

Original reference code written for the jarvis-showcase repository. It uses
only the Python standard library, runs on synthetic data against an
in-memory fake broker, and cannot open a network connection or place a real
order. It is not code from JARVIS and contains no trading strategy.

Modules:
    host_guard   1. sandbox-only host guard
    orders       2. order state machine that reconciles instead of resending
    risk_limits  3. risk limits that can only tighten, with loss breakers
    run_control  4. stop/lock controller that defaults to stopped
    readiness    5. readiness-check registry and source-hash pinning
    ledgers      6. evidence ledgers that refuse to mix
    fdr          7. Benjamini-Hochberg false-discovery-rate control
    fake_broker  deterministic in-memory broker used by the patterns above
    synthetic    seeded random-walk prices (noise by construction)
"""

__version__ = "1.0.0"
