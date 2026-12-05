#!/usr/bin/env python3
"""Random differential fuzzing for the RV64IM core."""
from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import run_tests64  # noqa: E402

R_OPS = ["add", "sub", "sll", "slt", "sltu", "xor", "srl", "sra", "or", "and"]
M_OPS = ["mul", "mulh", "mulhsu", "mulhu", "div", "divu", "rem", "remu"]
I_OPS = ["addi", "slti", "sltiu", "xori", "ori", "andi"]
W_OPS = ["addw", "subw", "sllw", "srlw", "sraw", "mulw", "divw", "divuw", "remw", "remuw"]
SH_OPS = ["slli", "srli", "srai"]


def pool_init(rng: random.Random, count: int = 30) -> tuple[list[str], list[int]]:
    vals = [rng.getrandbits(64) for _ in range(count)]
    lines = ["    la x31, pool"]
    for i, v in enumerate(vals, 1):
        lines.append(f"    ld x{i}, {(i - 1) * 8}(x31)")
    return lines, vals


def gen_alu(rng: random.Random, n: int) -> str:
    init, vals = pool_init(rng)
    lines = [".text", ".globl _start", "_start:"] + init
    regs = list(range(1, 31))
    for _ in range(n):
        kind = rng.random()
        rd = rng.choice(regs)
        rs1 = rng.choice(regs)
        if kind < 0.35:
            op = rng.choice(R_OPS)
            rs2 = rng.choice(regs)
            lines.append(f"    {op} x{rd}, x{rs1}, x{rs2}")
        elif kind < 0.50:
            op = rng.choice(I_OPS)
            imm = rng.choice([-2048, 2047, rng.randint(-2048, 2047)])
            lines.append(f"    {op} x{rd}, x{rs1}, {imm}")
        elif kind < 0.60:
            op = rng.choice(SH_OPS)
            lines.append(f"    {op} x{rd}, x{rs1}, {rng.randint(0, 63)}")
        elif kind < 0.70:
            op = rng.choice(["addiw", "slliw", "srliw", "sraiw"])
            if op == "addiw":
                lines.append(f"    addiw x{rd}, x{rs1}, {rng.randint(-2048, 2047)}")
            else:
                lines.append(f"    {op} x{rd}, x{rs1}, {rng.randint(0, 31)}")
        elif kind < 0.85:
            op = rng.choice(W_OPS)
            rs2 = rng.choice(regs)
            lines.append(f"    {op} x{rd}, x{rs1}, x{rs2}")
        else:
            op = rng.choice(M_OPS)
            rs2 = rng.choice(regs)
            lines.append(f"    {op} x{rd}, x{rs1}, x{rs2}")
    lines += ["    li a0, 0", "    li a7, 93", "    ecall",
              ".data", ".align 3", "pool:"]
    for v in vals:
        lines.append(f"    .dword  0x{v:016x}")
    return "\n".join(lines) + "\n"


def gen_mem(rng: random.Random, n: int) -> str:
    init, vals = pool_init(rng)
    lines = [".text", ".globl _start", "_start:"] + init + ["    li x31, 0x12000"]
    regs = list(range(1, 31))
    for _ in range(n):
        reg = rng.choice(regs)
        kind = rng.random()
        if kind < 0.3:
            off = rng.choice([0, 8, 16, 24])
            lines.append(f"    sd x{reg}, {off}(x31)")
            lines.append(f"    ld x{rng.choice(regs)}, {off}(x31)")
        elif kind < 0.55:
            off = rng.choice([0, 4, 8, 12])
            lines.append(f"    sw x{reg}, {off}(x31)")
            lines.append(f"    lwu x{rng.choice(regs)}, {off}(x31)")
            lines.append(f"    lw x{rng.choice(regs)}, {off}(x31)")
        elif kind < 0.8:
            off = rng.choice([0, 2, 4, 6, 8])
            lines.append(f"    sh x{reg}, {off}(x31)")
            lines.append(f"    lhu x{rng.choice(regs)}, {off}(x31)")
            lines.append(f"    lh x{rng.choice(regs)}, {off}(x31)")
        else:
            off = rng.randint(0, 15)
            lines.append(f"    sb x{reg}, {off}(x31)")
            lines.append(f"    lbu x{rng.choice(regs)}, {off}(x31)")
            lines.append(f"    lb x{rng.choice(regs)}, {off}(x31)")
    lines += ["    li a0, 0", "    li a7, 93", "    ecall",
              ".data", ".align 3", "pool:"]
    for v in vals:
        lines.append(f"    .dword  0x{v:016x}")
    return "\n".join(lines) + "\n"


def gen_branch(rng: random.Random, n: int) -> str:
    init, vals = pool_init(rng)
    lines = [".text", ".globl _start", "_start:"] + init
    ops = ["beq", "bne", "blt", "bge", "bltu", "bgeu"]
    regs = list(range(1, 31))
    for i in range(n):
        op = rng.choice(ops)
        dest = rng.choice(regs)
        a = rng.choice(regs)
        b = rng.choice(regs)
        lines += [
            f"    li x{dest}, 0",
            f"    {op} x{a}, x{b}, T{i}",
            f"    addi x{dest}, x0, 1",
            f"    j E{i}",
            f"T{i}:",
            f"    addi x{dest}, x0, 2",
            f"E{i}:",
        ]
    lines += ["    li a0, 0", "    li a7, 93", "    ecall",
              ".data", ".align 3", "pool:"]
    for v in vals:
        lines.append(f"    .dword  0x{v:016x}")
    return "\n".join(lines) + "\n"



def gen_c(rng: random.Random, n: int) -> str:
    init, vals = pool_init(rng)
    lines = [".text", ".globl _start", "_start:"] + init + ["    li x2, 0x1fff0", "    li x15, 0x12000"]
    c_rd = [8, 9, 10, 11, 12, 13, 14]
    c_all = [r for r in range(1, 31) if r != 15 and r != 2]
    for _ in range(n):
        kind = rng.random()
        if kind < 0.25:
            op = rng.choice(["c.li", "c.addi", "c.addiw", "c.andi"])
            rd = rng.choice(c_rd)
            imm = rng.choice([-32, 31, rng.randint(-32, 31)])
            lines.append(f"    {op} x{rd}, {imm}")
        elif kind < 0.35:
            op = rng.choice(["c.slli", "c.srli", "c.srai"])
            rd = rng.choice(c_rd)
            lines.append(f"    {op} x{rd}, {rng.randint(0, 63)}")
        elif kind < 0.45:
            rd = rng.choice(c_all)
            rs = rng.choice(c_all)
            if rd == 0 or rs == 0:
                continue
            lines.append(f"    c.{rng.choice(['mv', 'add'])} x{rd}, x{rs}")
        elif kind < 0.55:
            rd = rng.choice(c_rd)
            rs = rng.choice(c_rd)
            lines.append(f"    {rng.choice(['c.sub', 'c.xor', 'c.or', 'c.and', 'c.subw', 'c.addw'])} x{rd}, x{rs}")
        elif kind < 0.60:
            rd = rng.choice(c_all)
            if rd == 0 or rd == 2:
                continue
            lines.append(f"    c.lui x{rd}, {rng.choice([0x1000, 0x2000, 0x1F000, -4096])}")
        elif kind < 0.70:
            rd = rng.choice(c_rd)
            off = rng.randrange(0, 256, 8)
            lines.append(f"    c.ld x{rd}, {off}(x15)")
        elif kind < 0.78:
            rs = rng.choice(c_rd)
            off = rng.randrange(0, 256, 8)
            lines.append(f"    c.sd x{rs}, {off}(x15)")
        elif kind < 0.84:
            rd = rng.choice(c_rd)
            off = rng.randrange(0, 128, 4)
            lines.append(f"    c.lw x{rd}, {off}(x15)")
        elif kind < 0.88:
            rs = rng.choice(c_rd)
            off = rng.randrange(0, 128, 4)
            lines.append(f"    c.sw x{rs}, {off}(x15)")
        elif kind < 0.92:
            rd = rng.choice(c_all)
            if rd == 0:
                continue
            off = rng.choice([0, 8])
            lines.append(f"    c.ldsp x{rd}, {off}(sp)")
        elif kind < 0.95:
            rs = rng.choice(c_all)
            if rs == 0:
                continue
            off = rng.choice([0, 8])
            lines.append(f"    c.sdsp x{rs}, {off}(sp)")
        elif kind < 0.97:
            rd = rng.choice(c_rd)
            off = rng.randrange(8, 1024, 8)
            lines.append(f"    c.addi4spn x{rd}, sp, {off}")
        else:
            lines.append("    c.addi16sp -16")
            lines.append("    c.addi16sp 16")
    for i in range(6):
        rd = rng.choice(c_rd)
        lines += [
            f"    c.li x{rd}, 0",
            f"    {'c.beqz' if i % 2 == 0 else 'c.bnez'} x{rd}, C{i}",
            f"    c.addi x{rd}, 1",
            f"C{i}:",
            f"    c.j C{i}done",
            f"    c.addi x{rd}, 2",
            f"C{i}done:",
        ]
    lines += ["    li a0, 0", "    li a7, 93", "    ecall",
              ".data", ".align 3", "pool:"]
    for v in vals:
        lines.append(f"    .dword  0x{v:016x}")
    return "\n".join(lines) + "\n"


def gen_amo(rng: random.Random, n: int) -> str:
    init, vals = pool_init(rng)
    lines = [".text", ".globl _start", "_start:"] + init + ["    li x15, 0x12000", "    sd x1, 0(x15)"]
    ops = ["amoadd", "amoswap", "amoxor", "amoand", "amoor", "amomax", "amomin", "amomaxu", "amominu"]
    regs = [r for r in range(1, 31) if r != 15]
    for _ in range(n):
        op = rng.choice(ops)
        suf = rng.choice(["d", "w"])
        rd = rng.choice(regs)
        rs = rng.choice(regs)
        lines.append(f"    {op}.{suf} x{rd}, x{rs}, (x15)")
    lines += [
        "    lr.d x10, (x15)",
        "    addi x11, x10, 1",
        "    sc.d x12, x11, (x15)",
        "    sc.d x13, x11, (x15)",
        "    ld x14, 0(x15)",
        "    li a0, 0",
        "    li a7, 93",
        "    ecall",
        ".data", ".align 3", "pool:",
    ]
    for v in vals:
        lines.append(f"    .dword  0x{v:016x}")
    return "\n".join(lines) + "\n"

GENS = {"alu": gen_alu, "mem": gen_mem, "branch": gen_branch, "c": gen_c, "amo": gen_amo}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=12)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--kind", choices=sorted(GENS) + ["all"], default="all")
    ap.add_argument("--n", type=int, default=150)
    ap.add_argument("--ticks", type=int, default=60)
    ap.add_argument("--max-steps", type=int, default=300000)
    ap.add_argument("--stop", action="store_true")
    args = ap.parse_args()
    run_tests64.ensure_tools(False)
    fuzz_dir = ROOT / "build64" / "fuzz"
    fuzz_dir.mkdir(parents=True, exist_ok=True)
    kinds = list(GENS) if args.kind == "all" else [args.kind]
    ns = SimpleNamespace(ticks=args.ticks, max_steps=args.max_steps, no_build=True)
    total = 0
    passed = 0
    failed = []
    for i in range(args.count):
        kind = kinds[i % len(kinds)]
        seed = args.seed + i
        rng = random.Random(seed)
        source = GENS[kind](rng, args.n)
        path = fuzz_dir / f"fuzz64_{kind}_{seed}.S"
        path.write_text(source, encoding="utf-8")
        total += 1
        try:
            ok = run_tests64.run_one(path, ns)
        except Exception as exc:
            print(f"  ERROR: {exc}")
            ok = False
        if ok:
            passed += 1
        else:
            failed.append(str(path))
            if args.stop:
                break
    print(f"\nfuzz64: {passed}/{total} passed")
    if failed:
        print("failed:")
        for f in failed:
            print(" ", f)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
