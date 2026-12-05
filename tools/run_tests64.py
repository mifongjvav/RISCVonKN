#!/usr/bin/env python3
"""Differential RV64IM test runner (raw image toolchain)."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NEKOC_NAME = "nekoc.exe" if os.name == "nt" else "nekoc"
NEKOC = Path(os.environ.get("NEKOC", ROOT / "tools" / "nekoc" / NEKOC_NAME))
BUILD = ROOT / "build64"
CASES = BUILD / "cases"
INTERP = BUILD / "interpreter64.bcmkn"
REF = BUILD / ("ref64.exe" if os.name == "nt" else "ref64")


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"command failed ({p.returncode}): {' '.join(map(str, cmd))}\n{p.stdout}\n{p.stderr}")
    return p


def ensure_tools(no_build: bool) -> None:
    BUILD.mkdir(exist_ok=True)
    CASES.mkdir(parents=True, exist_ok=True)
    src = ROOT / "src" / "rv64.ts"
    if not no_build and (not INTERP.exists() or INTERP.stat().st_mtime < src.stat().st_mtime):
        print("[build] rv64 interpreter")
        run([str(NEKOC), "build", str(src), "-o", str(INTERP)])
    if not no_build and (not REF.exists() or REF.stat().st_mtime < (ROOT / "ref64" / "ref64.go").stat().st_mtime):
        print("[build] rv64 reference")
        run(["go", "build", "-o", str(REF), str(ROOT / "ref64" / "ref64.go")])


def list_values(snap: dict, name: str) -> list:
    key = "kn-list-" + name
    if key not in snap.get("lists", {}):
        raise KeyError(f"list {name!r} missing")
    return snap["lists"][key]


def compare(name: str, ref: dict, snap: dict, result: list) -> list[str]:
    errors: list[str] = []
    ts = {
        "exit": int(result[0]) if len(result) > 0 else None,
        "steps": int(result[1]) if len(result) > 1 else None,
        "error": int(result[2]) if len(result) > 2 else None,
        "fault_pc": int(result[3]) if len(result) > 3 else None,
        "pc": int(result[4]) if len(result) > 4 else None,
        "syscalls": int(result[5]) if len(result) > 5 else None,
        "faulted": int(result[7]) if len(result) > 7 else None,
    }
    if ts["exit"] != int(ref["exit"]):
        errors.append(f"exit: ref={ref['exit']} ts={ts['exit']}")
    if ts["error"] != int(ref["error"]):
        errors.append(f"error: ref={ref['error']} ts={ts['error']}")
    if ts["faulted"] != (1 if ref["faulted"] else 0):
        errors.append(f"faulted: ref={ref['faulted']} ts={ts['faulted']}")
    if ts["steps"] != int(ref["steps"]):
        errors.append(f"steps: ref={ref['steps']} ts={ts['steps']}")
    if ts["pc"] != int(ref["pc"]):
        errors.append(f"pc: ref=0x{int(ref['pc']):x} ts=0x{ts['pc']:x}")
    if ts["fault_pc"] != int(ref["fault_pc"]):
        errors.append(f"fault_pc: ref=0x{int(ref['fault_pc']):x} ts=0x{ts['fault_pc']:x}")
    ref_out = bytes.fromhex(ref["output_hex"])
    ts_out = bytes(int(x) & 255 for x in list_values(snap, "outBytes"))
    if ref_out != ts_out:
        errors.append(f"output: ref={ref_out!r} ts={ts_out!r}")
    regs = [int(x) & 0xFFFFFFFF for x in list_values(snap, "regs")]
    if len(regs) < 64:
        errors.append(f"only {len(regs)} register words")
    else:
        diffs = []
        for i in range(32):
            v = (regs[2 * i] & 0xFFFFFFFF) | ((regs[2 * i + 1] & 0xFFFFFFFF) << 32)
            r = int(ref["regs"][i]) & 0xFFFFFFFFFFFFFFFF
            if v != r:
                diffs.append(f"x{i}: ref=0x{r:016x} ts=0x{v:016x}")
        if diffs:
            errors.append("regs: " + ", ".join(diffs))
    if ts["syscalls"] != int(ref["syscalls"]):
        errors.append(f"syscalls: ref={ref['syscalls']} ts={ts['syscalls']}")
    return errors


def run_one(test: Path, args: argparse.Namespace) -> bool:
    name = test.stem
    image = CASES / f"{name}.bin"
    manifest = CASES / f"{name}.manifest.json"
    refjson = CASES / f"{name}.ref.json"
    case = CASES / f"{name}.bcmkn"
    snap_path = CASES / f"{name}.snap.json"
    input_path = test.with_suffix(".in")
    print(f"[{name}]")
    run([sys.executable, str(ROOT / "tools" / "rvasm.py"), str(test), "--rv64", "-o", str(image),
         "--manifest", str(manifest)])
    extra_ref = ["-input", str(input_path)] if input_path.exists() else []
    run([str(REF), "-manifest", str(manifest), "-max-steps", str(args.max_steps), "-json", str(refjson)] + extra_ref)
    ref = json.load(open(refjson, encoding="utf-8"))
    extra_case = ["--input", str(input_path)] if input_path.exists() else []
    run([sys.executable, str(ROOT / "tools" / "mkcase64.py"), "--base", str(INTERP), "--manifest", str(manifest),
         "--max-steps", str(args.max_steps), "-o", str(case), "--case-manifest", str(CASES / f"{name}.case.json")] + extra_case)
    t0 = time.time()
    run([str(NEKOC), "run", str(case), "--ticks", str(args.ticks), "--out", str(snap_path)])
    dt = time.time() - t0
    snap = json.load(open(snap_path, encoding="utf-8"))
    result = list_values(snap, "result")
    if not result:
        print(f"  FAIL (no result after {args.ticks} ticks, {dt:.2f}s)")
        return False
    errors = compare(name, ref, snap, result)
    if errors:
        print(f"  FAIL ({dt:.2f}s)")
        for e in errors:
            print("   ", e)
        print(f"  ref: {refjson}\n  snap: {snap_path}")
        return False
    print(f"  ok ({dt:.2f}s, {ref['steps']} instrs, exit={ref['exit']})")
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("tests", nargs="*")
    ap.add_argument("--ticks", type=int, default=60)
    ap.add_argument("--max-steps", type=int, default=300000)
    ap.add_argument("--no-build", action="store_true")
    args = ap.parse_args()
    ensure_tools(args.no_build)
    if args.tests:
        paths = []
        for t in args.tests:
            p = Path(t)
            if p.suffix.lower() == ".s":
                paths.append(p if p.is_absolute() else ROOT / p)
            else:
                paths.extend(sorted((ROOT / "tests64").glob(t + ".S")))
    else:
        paths = sorted((ROOT / "tests64").glob("*.S"))
    if not paths:
        print("no tests", file=sys.stderr)
        return 1
    ok = 0
    failed = []
    for test in paths:
        try:
            if run_one(test, args):
                ok += 1
            else:
                failed.append(test.name)
        except Exception as exc:
            print(f"[{test.name}] ERROR: {exc}")
            failed.append(test.name)
    print(f"\n{ok}/{len(paths)} passed")
    if failed:
        print("failed:", ", ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
