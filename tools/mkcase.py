#!/usr/bin/env python3
"""Convert an ELF32 RISC-V executable into a runnable RISCVonKN .bcmkn case.

The interpreter is compiled once.  Each case is a copy of that work with the
preloaded memory list, config list and result lists replaced.  This avoids
running an ELF loader or decoding a multi-megabyte image inside Kitten N.
"""
from __future__ import annotations

import argparse
import json
import struct
import sys

MEM_BYTES = 131072
MEM_WORDS = 32768
STACK_TOP = 131072


def parse_elf(path: str) -> tuple[int, list[tuple[int, bytes, int]]]:
    data = open(path, "rb").read()
    if data[:4] != b"\x7fELF" or data[4] != 1 or data[5] != 1:
        raise ValueError("not a little-endian ELF32 file")
    (e_type, e_machine, e_version, e_entry, e_phoff, e_shoff, e_flags,
     e_ehsize, e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx) = struct.unpack_from("<HHIIIIIHHHHHH", data, 16)
    if e_machine != 243:
        raise ValueError(f"not RISC-V (e_machine={e_machine})")
    segments: list[tuple[int, bytes, int]] = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_flags, p_align = struct.unpack_from("<IIIIIIII", data, off)
        if p_type == 1:  # PT_LOAD
            blob = data[p_offset:p_offset + p_filesz]
            if p_vaddr + p_memsz > MEM_BYTES:
                raise ValueError(f"segment 0x{p_vaddr:x}+0x{p_memsz:x} outside guest memory")
            segments.append((p_vaddr, blob, p_memsz))
    return e_entry, segments


def find_list(doc: dict, name: str) -> dict:
    for v in doc["variables"]["variablesDict"].values():
        if v.get("type") == "list" and v.get("name") == name:
            return v
    raise KeyError(f"list {name!r} not found in work")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="compiled interpreter .bcmkn")
    ap.add_argument("--elf", required=True, help="ELF32 RISC-V executable")
    ap.add_argument("-o", "--out", required=True, help="output case .bcmkn")
    ap.add_argument("--max-steps", type=int, default=200000)
    ap.add_argument("--stack-top", type=lambda x: int(x, 0), default=STACK_TOP)
    ap.add_argument("--manifest", help="optional case manifest JSON")
    ap.add_argument("--input", help="optional stdin data file")
    args = ap.parse_args()

    entry, segments = parse_elf(args.elf)
    memory = bytearray(MEM_BYTES)
    end = 0
    for vaddr, blob, memsz in segments:
        memory[vaddr:vaddr + len(blob)] = blob
        end = max(end, vaddr + memsz)
    if end > MEM_BYTES:
        raise ValueError("image does not fit guest memory")
    if end > args.stack_top - 4096:
        raise ValueError(f"image end 0x{end:x} collides with stack below 0x{args.stack_top:x}")
    words = list(struct.unpack("<%dI" % MEM_WORDS, bytes(memory)))

    doc = json.load(open(args.base, encoding="utf-8"))
    find_list(doc, "mem")["value"] = words
    find_list(doc, "config")["value"] = [entry, args.max_steps, args.stack_top, (end + 15) & ~15]
    find_list(doc, "regs")["value"] = [0] * 32
    find_list(doc, "result")["value"] = []
    find_list(doc, "outBytes")["value"] = []
    stdin_data = b""
    if args.input:
        stdin_data = open(args.input, "rb").read()
    find_list(doc, "stdin")["value"] = list(stdin_data)

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    manifest = {
        "base": args.base,
        "elf": args.elf,
        "out": args.out,
        "entry": entry,
        "end": end,
        "heap_base": (end + 15) & ~15,
        "max_steps": args.max_steps,
        "memory_bytes": MEM_BYTES,
        "stdin_bytes": len(stdin_data),
    }
    if args.manifest:
        with open(args.manifest, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
    print(f"case {args.out}: entry=0x{entry:x} end=0x{end:x} {len(words)} memory words")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)
