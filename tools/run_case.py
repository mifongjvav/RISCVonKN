#!/usr/bin/env python3
"""Assemble and run one RISC-V program on the NekoC RV32IM interpreter."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import run_tests  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("source", help=".S assembly file")
    ap.add_argument("--ticks", type=int, default=60)
    ap.add_argument("--max-steps", type=int, default=200000)
    ap.add_argument("--compare", action="store_true", help="also run the Go reference and diff")
    ap.add_argument("--no-build", action="store_true")
    args = ap.parse_args()
    run_tests.ensure_tools(args.no_build)
    src = Path(args.source)
    if not src.is_absolute():
        src = ROOT / src
    name = src.stem
    elf = run_tests.CASES / f"{name}.elf"
    case = run_tests.CASES / f"{name}.bcmkn"
    snap_path = run_tests.CASES / f"{name}.snap.json"
    run_tests.run([sys.executable, str(ROOT / "tools" / "rvasm.py"), str(src), "-o", str(elf),
                   "--manifest", str(run_tests.CASES / f"{name}.json")])
    input_path = src.with_suffix(".in")
    extra = ["--input", str(input_path)] if input_path.exists() else []
    run_tests.run([sys.executable, str(ROOT / "tools" / "mkcase.py"), "--base", str(run_tests.INTERP),
                   "--elf", str(elf), "--max-steps", str(args.max_steps), "-o", str(case)] + extra)
    print(f"run {case} ({args.ticks} ticks)")
    sys.stdout.flush()
    run_tests.run([str(run_tests.NEKOC), "run", str(case), "--ticks", str(args.ticks), "--out", str(snap_path)])
    snap = run_tests.load_snapshot(snap_path)
    result = run_tests.list_values(snap, "result")
    out = bytes(int(x) & 255 for x in run_tests.list_values(snap, "outBytes"))
    regs = [int(x) & 0xFFFFFFFF for x in run_tests.list_values(snap, "regs")]
    print("--- output ---")
    sys.stdout.flush()
    sys.stdout.buffer.write(out)
    sys.stdout.buffer.flush()
    if out and not out.endswith(b"\n"):
        print()
    print("--- result ---")
    if not result:
        print("no result (still running / timeout)")
        return 1
    names = ["exit", "steps", "error", "fault_pc", "pc", "syscalls", "last_sys", "faulted"]
    for n, v in zip(names, result):
        if n in ("fault_pc", "pc"):
            print(f"{n:9s} 0x{int(v) & 0xFFFFFFFF:08x}")
        else:
            print(f"{n:9s} {int(v)}")
    print("--- registers ---")
    for i in range(0, 32, 4):
        print("  ".join(f"x{j:<2d}={regs[j]:08x}" for j in range(i, i + 4)))
    if args.compare:
        refjson = run_tests.CASES / f"{name}.ref.json"
        ref_extra = ["-input", str(input_path)] if input_path.exists() else []
        run_tests.run([str(run_tests.REF), "-elf", str(elf), "-max-steps", str(args.max_steps), "-json", str(refjson)] + ref_extra)
        ref = json.load(open(refjson, encoding="utf-8"))
        errors = run_tests.compare(name, ref, snap, result)
        if errors:
            print("--- compare: FAIL ---")
            for e in errors:
                print(" ", e)
            return 1
        print("--- compare: ok ---")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
