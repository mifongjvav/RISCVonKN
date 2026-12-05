#!/usr/bin/env python3
"""Assemble and run one RV64 program on the NekoC RV64 interpreter."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import run_tests64  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("source", help=".S assembly file")
    ap.add_argument("--ticks", type=int, default=60)
    ap.add_argument("--max-steps", type=int, default=300000)
    ap.add_argument("--compare", action="store_true")
    ap.add_argument("--no-build", action="store_true")
    args = ap.parse_args()
    run_tests64.ensure_tools(args.no_build)
    src = Path(args.source)
    if not src.is_absolute():
        src = ROOT / src
    name = src.stem
    image = run_tests64.CASES / f"{name}.bin"
    manifest = run_tests64.CASES / f"{name}.manifest.json"
    case = run_tests64.CASES / f"{name}.bcmkn"
    snap_path = run_tests64.CASES / f"{name}.snap.json"
    input_path = src.with_suffix(".in")
    extra = ["--input", str(input_path)] if input_path.exists() else []
    run_tests64.run([sys.executable, str(ROOT / "tools" / "rvasm.py"), str(src), "--rv64",
                     "-o", str(image), "--manifest", str(manifest)])
    run_tests64.run([sys.executable, str(ROOT / "tools" / "mkcase64.py"), "--base", str(run_tests64.INTERP),
                     "--manifest", str(manifest), "--max-steps", str(args.max_steps), "-o", str(case)] + extra)
    print(f"run {case} ({args.ticks} ticks)")
    sys.stdout.flush()
    run_tests64.run([str(run_tests64.NEKOC), "run", str(case), "--ticks", str(args.ticks), "--out", str(snap_path)])
    snap = json.load(open(snap_path, encoding="utf-8"))
    result = run_tests64.list_values(snap, "result")
    out = bytes(int(x) & 255 for x in run_tests64.list_values(snap, "outBytes"))
    words = [int(x) & 0xFFFFFFFF for x in run_tests64.list_values(snap, "regs")]
    print("--- output ---")
    sys.stdout.flush()
    sys.stdout.buffer.write(out)
    sys.stdout.buffer.flush()
    print("--- result ---")
    if not result:
        print("no result (timeout)")
        return 1
    names = ["exit", "steps", "error", "fault_pc", "pc", "syscalls", "last_sys", "faulted"]
    for n, v in zip(names, result):
        if n in ("fault_pc", "pc"):
            print(f"{n:9s} 0x{int(v) & 0xFFFFFFFF:x}")
        else:
            print(f"{n:9s} {int(v)}")
    print("--- registers ---")
    regs = [(words[2 * i] | (words[2 * i + 1] << 32)) & 0xFFFFFFFFFFFFFFFF for i in range(32)]
    for i in range(0, 32, 2):
        print("  ".join(f"x{j:<2d}={regs[j]:016x}" for j in range(i, i + 2)))
    if args.compare:
        refjson = run_tests64.CASES / f"{name}.ref.json"
        ref_extra = ["-input", str(input_path)] if input_path.exists() else []
        run_tests64.run([str(run_tests64.REF), "-manifest", str(manifest), "-max-steps", str(args.max_steps),
                         "-json", str(refjson)] + ref_extra)
        ref = json.load(open(refjson, encoding="utf-8"))
        errors = run_tests64.compare(name, ref, snap, result)
        if errors:
            print("--- compare: FAIL ---")
            for e in errors:
                print(" ", e)
            return 1
        print("--- compare: ok ---")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
