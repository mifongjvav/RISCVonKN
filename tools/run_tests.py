#!/usr/bin/env python3
"""Differential test runner for RISCVonKN.

For every .S file:
  assemble -> ELF32 -> reference Go emulator (oracle)
  patch a compiled NekoC interpreter work with the same memory image
  run headless NekoC -> snapshot
  compare output bytes, exit code, trap code, PC, step count and registers.
"""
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
BUILD = ROOT / "build"
CASES = BUILD / "cases"
INTERP = BUILD / "interpreter.bcmkn"
REF = BUILD / ("ref.exe" if os.name == "nt" else "ref")


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    p = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if p.returncode != 0:
        raise RuntimeError(f"command failed ({p.returncode}): {' '.join(map(str, cmd))}\n{p.stdout}\n{p.stderr}")
    return p


def ensure_tools(no_build: bool) -> None:
    BUILD.mkdir(exist_ok=True)
    CASES.mkdir(parents=True, exist_ok=True)
    src = ROOT / "src" / "main.ts"
    if not no_build and (not INTERP.exists() or INTERP.stat().st_mtime < src.stat().st_mtime):
        print("[build] interpreter")
        run([str(NEKOC), "build", str(src), "-o", str(INTERP)])
    if not no_build and (not REF.exists() or REF.stat().st_mtime < (ROOT / "ref" / "ref.go").stat().st_mtime):
        print("[build] reference emulator")
        run(["go", "build", "-o", str(REF), str(ROOT / "ref" / "ref.go")])


def load_snapshot(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def list_values(snap: dict, name: str) -> list:
    key = "kn-list-" + name
    lists = snap.get("lists", {})
    if key not in lists:
        # Fall back to display names if IDs change.
        names = snap.get("variable_names", {})
        for vid, disp in names.items():
            if disp == name and vid in lists:
                return lists[vid]
        raise KeyError(f"list {name!r} missing (have {list(lists)})")
    return lists[key]


def set_list(doc: dict, name: str, value: list) -> None:
    for v in doc["variables"]["variablesDict"].values():
        if v.get("type") == "list" and v.get("name") == name:
            v["value"] = value
            return
    raise KeyError(f"list {name!r} not found")


def compare(test: str, ref: dict, snap: dict, result: list) -> list[str]:
    errors: list[str] = []
    ts_exit = int(result[0]) if len(result) > 0 else None
    ts_steps = int(result[1]) if len(result) > 1 else None
    ts_error = int(result[2]) if len(result) > 2 else None
    ts_fault_pc = int(result[3]) if len(result) > 3 else None
    ts_pc = int(result[4]) if len(result) > 4 else None
    ts_faulted = int(result[7]) if len(result) > 7 else None
    if ts_exit != int(ref["exit"]):
        errors.append(f"exit: ref={ref['exit']} ts={ts_exit}")
    if ts_error != int(ref["error"]):
        errors.append(f"error: ref={ref['error']} ts={ts_error}")
    if ts_faulted != (1 if ref["faulted"] else 0):
        errors.append(f"faulted: ref={ref['faulted']} ts={ts_faulted}")
    if ts_steps != int(ref["steps"]):
        errors.append(f"steps: ref={ref['steps']} ts={ts_steps}")
    if ts_pc != int(ref["pc"]):
        errors.append(f"pc: ref=0x{int(ref['pc']):x} ts=0x{ts_pc:x}" if ts_pc is not None else "pc missing")
    if ts_fault_pc != int(ref["fault_pc"]):
        errors.append(f"fault_pc: ref=0x{int(ref['fault_pc']):x} ts=0x{ts_fault_pc:x}" if ts_fault_pc is not None else "fault_pc missing")
    ref_out = bytes.fromhex(ref["output_hex"])
    try:
        ts_out = bytes(int(x) & 255 for x in list_values(snap, "outBytes"))
    except KeyError:
        ts_out = b""
    if ts_out != ref_out:
        errors.append(f"output: ref={ref_out!r} ts={ts_out!r}")
    regs = [int(x) & 0xFFFFFFFF for x in list_values(snap, "regs")]
    if len(regs) < 32:
        errors.append(f"only {len(regs)} registers")
    else:
        diffs = []
        for i in range(32):
            r = int(ref["regs"][i]) & 0xFFFFFFFF
            t = regs[i] & 0xFFFFFFFF
            if r != t:
                diffs.append(f"x{i}: ref=0x{r:08x} ts=0x{t:08x}")
        if diffs:
            errors.append("regs: " + ", ".join(diffs))
    if abs(int(ref["syscalls"]) - int(result[5]) if len(result) > 5 else 0) != 0:
        errors.append(f"syscalls: ref={ref['syscalls']} ts={result[5] if len(result) > 5 else '?'}")
    return errors


def run_one(test: Path, args: argparse.Namespace) -> bool:
    name = test.stem
    elf = CASES / f"{name}.elf"
    manifest = CASES / f"{name}.json"
    refjson = CASES / f"{name}.ref.json"
    case = CASES / f"{name}.bcmkn"
    snap_path = CASES / f"{name}.snap.json"
    print(f"[{name}]")
    run([sys.executable, str(ROOT / "tools" / "rvasm.py"), str(test), "-o", str(elf), "--manifest", str(manifest)])
    input_path = test.with_suffix(".in")
    extra_ref = ["-input", str(input_path)] if input_path.exists() else []
    extra_case = ["--input", str(input_path)] if input_path.exists() else []
    run([str(REF), "-elf", str(elf), "-max-steps", str(args.max_steps), "-json", str(refjson)] + extra_ref)
    ref = json.load(open(refjson, encoding="utf-8"))
    run([sys.executable, str(ROOT / "tools" / "mkcase.py"), "--base", str(INTERP), "--elf", str(elf),
         "--max-steps", str(args.max_steps), "-o", str(case), "--manifest", str(CASES / f"{name}.case.json")] + extra_case)
    t0 = time.time()
    run([str(NEKOC), "run", str(case), "--ticks", str(args.ticks), "--out", str(snap_path)])
    dt = time.time() - t0
    snap = load_snapshot(snap_path)
    result = list_values(snap, "result")
    if not result:
        print(f"  FAIL (timeout: interpreter produced no result after {args.ticks} ticks, {dt:.2f}s)")
        print(f"  snapshot: {snap_path}")
        return False
    errors = compare(name, ref, snap, result)
    if errors:
        print(f"  FAIL ({dt:.2f}s)")
        for e in errors:
            print("   ", e)
        print(f"  ref: {refjson}")
        print(f"  snap: {snap_path}")
        return False
    print(f"  ok ({dt:.2f}s, {ref['steps']} instrs, exit={ref['exit']})")
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("tests", nargs="*", help="test names or paths (default: tests/*.S)")
    ap.add_argument("--ticks", type=int, default=60)
    ap.add_argument("--max-steps", type=int, default=200000)
    ap.add_argument("--no-build", action="store_true")
    ap.add_argument("--keep", action="store_true", help="keep all case artifacts (default: keep anyway)")
    args = ap.parse_args()
    ensure_tools(args.no_build)
    if args.tests:
        paths = []
        for t in args.tests:
            p = Path(t)
            if p.suffix.lower() == ".s":
                paths.append(p if p.is_absolute() else ROOT / p)
            else:
                paths.extend(sorted((ROOT / "tests").glob(t + ".S")))
    else:
        paths = sorted((ROOT / "tests").glob("*.S"))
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
