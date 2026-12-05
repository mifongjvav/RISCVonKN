#!/usr/bin/env python3
"""Build a runnable RV64 case from a raw image produced by rvasm.py --rv64."""
from __future__ import annotations

import argparse
import json
import struct
import sys

MEM_BYTES = 131072
MEM_WORDS = 32768
STACK_TOP = 131072


def find_list(doc: dict, name: str) -> dict:
    for v in doc["variables"]["variablesDict"].values():
        if v.get("type") == "list" and v.get("name") == name:
            return v
    raise KeyError(f"list {name!r} not found in work")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="compiled RV64 interpreter .bcmkn")
    ap.add_argument("--manifest", required=True, help="rvasm.py --rv64 manifest")
    ap.add_argument("-o", "--out", required=True, help="output case .bcmkn")
    ap.add_argument("--max-steps", type=int, default=300000)
    ap.add_argument("--stack-top", type=lambda x: int(x, 0), default=STACK_TOP)
    ap.add_argument("--input", help="optional stdin data file")
    ap.add_argument("--case-manifest", help="optional case manifest JSON")
    args = ap.parse_args()

    man = json.load(open(args.manifest, encoding="utf-8"))
    if not man.get("rv64"):
        raise ValueError("manifest is not RV64")
    image = open(man["elf"], "rb").read()
    base = int(man["base"])
    entry = int(man["entry"])
    if base + len(image) > MEM_BYTES:
        raise ValueError("image does not fit guest memory")
    if base + len(image) > args.stack_top - 4096:
        raise ValueError("image collides with stack")
    memory = bytearray(MEM_BYTES)
    memory[base:base + len(image)] = image
    words = list(struct.unpack("<%dI" % MEM_WORDS, bytes(memory)))

    doc = json.load(open(args.base, encoding="utf-8"))
    find_list(doc, "mem")["value"] = words
    heap_base = (base + len(image) + 15) & ~15
    find_list(doc, "config")["value"] = [entry, args.max_steps, args.stack_top, heap_base]
    find_list(doc, "regs")["value"] = [0] * 64
    find_list(doc, "result")["value"] = []
    find_list(doc, "outBytes")["value"] = []
    stdin_data = b""
    if args.input:
        stdin_data = open(args.input, "rb").read()
    find_list(doc, "stdin")["value"] = list(stdin_data)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    case = {
        "manifest": args.manifest,
        "out": args.out,
        "entry": entry,
        "heap_base": heap_base,
        "image_bytes": len(image),
        "max_steps": args.max_steps,
        "stdin_bytes": len(stdin_data),
    }
    if args.case_manifest:
        with open(args.case_manifest, "w", encoding="utf-8") as f:
            json.dump(case, f, indent=2)
    print(f"case {args.out}: entry=0x{entry:x} image={len(image)} bytes")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)
