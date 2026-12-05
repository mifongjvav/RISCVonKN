#!/usr/bin/env python3
"""Build and run the standard Go linux/riscv64 demo in Kitten N."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NEKOC = ROOT / "tools" / "nekoc" / "nekoc.exe"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="go/vm")
    ap.add_argument("--ticks", type=int, default=9000)
    ap.add_argument("--max-steps", type=int, default=1000000)
    ap.add_argument("--no-build", action="store_true")
    ap.add_argument("--out", default="build64/go-vm.json")
    args = ap.parse_args()

    if not args.no_build:
        subprocess.run(
            [sys.executable, str(ROOT / "tools" / "build_go_vm.py"),
             "--source", args.source,
             "--max-steps", str(args.max_steps)],
            cwd=ROOT, check=True,
        )

    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    proc = subprocess.run(
        [str(NEKOC), "run", str(ROOT / "dist" / "riscvonkn-go-runtime.bcmkn"),
         "--ticks", str(args.ticks), "--out", str(out)],
        cwd=ROOT, capture_output=True, text=True,
    )
    if proc.returncode != 0:
        print(proc.stdout)
        print(proc.stderr, file=sys.stderr)
        return proc.returncode
    doc = json.loads(out.read_text(encoding="utf-8"))
    logs = doc.get("logs") or []
    print("".join(logs), end="")
    result = (doc.get("lists") or {}).get("kn-list-result") or []
    names = ["exit", "steps", "error", "faultPc", "pc", "syscalls", "lastSyscall", "faulted"]
    for name, value in zip(names, result):
        print(f"{name:12s} {value}")
    return 0 if result and int(result[0]) == 0 and int(result[2]) == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
