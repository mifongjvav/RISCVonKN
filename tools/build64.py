#!/usr/bin/env python3
"""Build the RV64 interpreter work and Go oracle."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import run_tests64  # noqa: E402


def main() -> int:
    run_tests64.ensure_tools(False)
    print(f"interpreter: {run_tests64.INTERP}")
    print(f"reference:   {run_tests64.REF}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
