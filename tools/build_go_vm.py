#!/usr/bin/env python3
"""Build a standard Go linux/riscv64 binary into a sparse-memory RV64 .bcmkn.

Low 2 MiB is flat (Go ELF + initial stack); high virtual memory is a 4 KiB page
table over 2 MiB..2 GiB.  mmap reservations are virtual only; pages are
allocated on first access.  The Go runtime is real; this is the "trick 512 MB
reservation" experiment.

A single-hart shim replaces runtime.gcenable with `ret`: gcenable waits for
background sweep/scavenge goroutines that need a second OS thread, and the
fake clone syscall cannot provide one.  GOGC=off makes those workers
unnecessary for this demo.  clone/futex/signals remain no-ops.
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import run_tests64  # noqa: E402

MEM_BYTES = 2097152
MEM_WORDS = 524288
STACK_SP = 0x1FF000
STACK_TOP = STACK_SP + 16
MAX_VA = 0x80000000
PT_BASE = MEM_BYTES
PT_ENTRIES = (MAX_VA - PT_BASE) >> 12
PHYS_PAGES = 16
NEKOC = run_tests64.NEKOC


def find_list(doc: dict, name: str) -> dict:
    for v in doc["variables"]["variablesDict"].values():
        if v.get("type") == "list" and v.get("name") == name:
            return v
    raise KeyError(f"list {name!r} not found")


def patch_ret(elf: Path, symbol: str) -> None:
    """Replace a no-argument runtime function with `ret`.

    gcenable waits for two goroutines.  A single-hart interpreter has no
    second OS thread, so the wait would park the locked main M forever.  With
    GOGC=off those background workers are unnecessary for this demo.
    """
    data = bytearray(elf.read_bytes())
    nm = subprocess.run(["go", "tool", "nm", str(elf)], capture_output=True, text=True, check=True).stdout
    va = None
    for line in nm.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[-1] == symbol:
            va = int(parts[0], 16)
            break
    if va is None:
        raise RuntimeError(f"symbol {symbol} not found")
    e_phoff = struct.unpack_from("<Q", data, 32)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", data, 54)
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type, p_flags, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_align = struct.unpack_from("<IIQQQQQQ", data, off)
        if p_type == 1 and p_vaddr <= va < p_vaddr + p_filesz:
            file_off = p_offset + (va - p_vaddr)
            data[file_off:file_off + 4] = struct.pack("<I", 0x00008067)
            elf.write_bytes(data)
            return
    raise RuntimeError(f"symbol {symbol} is not in a PT_LOAD segment")


def parse_elf64(path: Path) -> tuple[int, list[tuple[int, bytes, int]]]:
    data = path.read_bytes()
    if data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        raise ValueError("expected little-endian ELF64")
    e_entry, e_phoff = struct.unpack_from("<QQ", data, 24)
    e_phentsize, e_phnum = struct.unpack_from("<HH", data, 54)
    segments = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type, p_flags, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_align = struct.unpack_from("<IIQQQQQQ", data, off)
        if p_type == 1:
            segments.append((p_vaddr, data[p_offset:p_offset + p_filesz], p_memsz))
    return e_entry, segments


def put64(mem: bytearray, addr: int, value: int) -> None:
    struct.pack_into("<Q", mem, addr, value & 0xFFFFFFFFFFFFFFFF)


def build_stack(mem: bytearray) -> None:
    # Linux initial stack: argc, argv, envp, auxv.
    sp = STACK_SP
    put64(mem, sp, 1)                    # argc
    put64(mem, sp + 8, sp + 0x300)       # argv[0]
    put64(mem, sp + 16, 0)               # argv[1]
    env = [
        "GOMAXPROCS=1",
        "GODEBUG=asyncpreemptoff=1",
        "GOGC=off",
        "GOTRACEBACK=none",
    ]
    env_addr = sp + 0x320
    for i, text in enumerate(env):
        put64(mem, sp + 24 + i * 8, env_addr)
        raw = text.encode() + b"\0"
        mem[env_addr:env_addr + len(raw)] = raw
        env_addr += 0x20
    put64(mem, sp + 24 + len(env) * 8, 0)  # envp null

    aux = sp + 64
    entries = [
        (6, 4096),                      # AT_PAGESZ
        (16, 0),                        # AT_HWCAP
        (26, 0),                        # AT_HWCAP2
        (25, sp + 0x400),               # AT_RANDOM
        (11, 0), (12, 0), (13, 0), (14, 0),
        (23, 0),                        # AT_SECURE
        (31, sp + 0x300),               # AT_EXECFN
        (15, sp + 0x420),               # AT_PLATFORM
        (0, 0),                         # AT_NULL
    ]
    for i, (tag, val) in enumerate(entries):
        put64(mem, aux + i * 16, tag)
        put64(mem, aux + i * 16 + 8, val)
    mem[sp + 0x300:sp + 0x300 + 3] = b"go\0"
    mem[sp + 0x420:sp + 0x420 + 8] = b"riscv64\0"
    # AT_RANDOM 16 zero bytes at sp+0x400 (deterministic).


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="go/vm")
    ap.add_argument("--out", default="dist/riscvonkn-go-runtime.bcmkn")
    ap.add_argument("--max-steps", type=int, default=1000000)
    args = ap.parse_args()
    src_dir = ROOT / args.source
    elf = ROOT / "build64" / "go-runtime.elf"
    env = os.environ.copy()
    env.update({"GOOS": "linux", "GOARCH": "riscv64", "CGO_ENABLED": "0"})
    subprocess.run(["go", "build", "-trimpath", "-o", str(elf), "."],
                   cwd=src_dir, env=env, check=True)
    patch_ret(elf, "runtime.gcenable")
    entry, segments = parse_elf64(elf)
    memory = bytearray(MEM_BYTES)
    end = 0
    for vaddr, blob, memsz in segments:
        if vaddr + memsz > MEM_BYTES:
            raise ValueError(f"Go segment 0x{vaddr:x}+0x{memsz:x} does not fit low 2 MiB")
        memory[vaddr:vaddr + len(blob)] = blob
        end = max(end, vaddr + memsz)
    if end > STACK_SP - 0x1000:
        raise ValueError("Go image collides with initial stack")
    build_stack(memory)

    base = ROOT / "build64" / "interpreter64vm.bcmkn"
    src = ROOT / "src" / "rv64vm.ts"
    if not base.exists() or base.stat().st_mtime < src.stat().st_mtime:
        subprocess.run([str(NEKOC), "build", str(src), "-o", str(base)], check=True)

    doc = json.load(open(base, encoding="utf-8"))
    words = list(struct.unpack("<%dI" % MEM_WORDS, bytes(memory)))
    find_list(doc, "mem")["value"] = words
    find_list(doc, "pt")["value"] = [0] * PT_ENTRIES
    find_list(doc, "phys")["value"] = [0] * (PHYS_PAGES * 1024)
    find_list(doc, "config")["value"] = [entry, args.max_steps, STACK_TOP, (end + 15) & ~15, 1, 0, 0x04000000]
    find_list(doc, "regs")["value"] = [0] * 64
    find_list(doc, "fregs")["value"] = [0] * 64
    find_list(doc, "result")["value"] = []
    find_list(doc, "outBytes")["value"] = []
    find_list(doc, "stdin")["value"] = []
    out = ROOT / args.out
    out.parent.mkdir(exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    print(f"entry 0x{entry:x} image_end 0x{end:x} stack 0x{STACK_SP:x}")
    print(f"PT {PT_ENTRIES} pages, phys pool {PHYS_PAGES} pages")
    print(f"output {out} ({out.stat().st_size} bytes)")
    print(f"run: .\\tools\\nekoc\\nekoc.exe run {out} --ticks 9000 --out go-vm.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
