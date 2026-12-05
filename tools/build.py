#!/usr/bin/env python3
"""Build the NekoC interpreter work and the Go reference oracle."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import run_tests  # noqa: E402


def main() -> int:
    run_tests.ensure_tools(False)
    print(f"interpreter: {run_tests.INTERP}")
    print(f"reference:   {run_tests.REF}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
