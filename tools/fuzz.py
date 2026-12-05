#!/usr/bin/env python3
"""Random differential fuzzing for the RV32IM interpreter.

Generates straight-line ALU, memory and structured-branch programs, then uses
the same differential pipeline as tools/run_tests.py.
"""
from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import run_tests  # noqa: E402

ALU_R = ["add", "sub", "sll", "slt", "sltu", "xor", "srl", "sra", "or", "and",
         "mul", "mulh", "mulhsu", "mulhu", "div", "divu", "rem", "remu"]
ALU_I = ["addi", "slti", "sltiu", "xori", "ori", "andi"]


def random_li(rng: random.Random, rd: int, value: int | None = None) -> str:
    if value is None:
        value = rng.getrandbits(32)
    return f"    li x{rd}, {value & 0xFFFFFFFF:#x}"


def gen_alu(rng: random.Random, n: int) -> str:
    lines = [".text", ".globl _start", "_start:"]
    for r in range(1, 32):
        if r == 2:
            continue
        lines.append(random_li(rng, r))
    for _ in range(n):
        kind = rng.random()
        rd = rng.randint(0, 31)
        rs1 = rng.randint(0, 31)
        if kind < 0.45:
            op = rng.choice(ALU_R)
            rs2 = rng.randint(0, 31)
            lines.append(f"    {op} x{rd}, x{rs1}, x{rs2}")
        elif kind < 0.85:
            op = rng.choice(ALU_I)
            imm = rng.choice([-2048, 2047, rng.randint(-2048, 2047)])
            lines.append(f"    {op} x{rd}, x{rs1}, {imm}")
        elif kind < 0.92:
            op = rng.choice(["slli", "srli", "srai"])
            sh = rng.randint(0, 31)
            lines.append(f"    {op} x{rd}, x{rs1}, {sh}")
        elif kind < 0.96:
            lines.append(f"    lui x{rd}, {rng.randint(0, 0xFFFFF):#x}")
        else:
            lines.append(f"    auipc x{rd}, {rng.randint(0, 0xFFFFF):#x}")
    lines += ["    li a0, 0", "    li a7, 93", "    ecall"]
    return "\n".join(lines) + "\n"


def gen_mem(rng: random.Random, n: int) -> str:
    lines = [".text", ".globl _start", "_start:",
             "    li x31, 0x12000",
             "    li x1, 0x11223344",
             "    li x2, 0x55667788"]
    for i in range(3, 31):
        lines.append(random_li(rng, i))
    for _ in range(n):
        kind = rng.random()
        base = rng.randint(0, 15) * 4
        if kind < 0.25:
            off = base
            lines.append(f"    sw x{rng.randint(1, 30)}, {off}(x31)")
            lines.append(f"    lw x{rng.randint(1, 30)}, {off}(x31)")
        elif kind < 0.5:
            off = base + 2
            lines.append(f"    sh x{rng.randint(1, 30)}, {off}(x31)")
            lines.append(f"    lhu x{rng.randint(1, 30)}, {off}(x31)")
            lines.append(f"    lh x{rng.randint(1, 30)}, {off}(x31)")
        elif kind < 0.75:
            off = base + rng.randint(0, 3)
            lines.append(f"    sb x{rng.randint(1, 30)}, {off}(x31)")
            lines.append(f"    lbu x{rng.randint(1, 30)}, {off}(x31)")
            lines.append(f"    lb x{rng.randint(1, 30)}, {off}(x31)")
        else:
            off = base
            lines.append(f"    lw x{rng.randint(1, 30)}, {off}(x31)")
    lines += ["    li a0, 0", "    li a7, 93", "    ecall"]
    return "\n".join(lines) + "\n"


def gen_branch(rng: random.Random, n: int) -> str:
    lines = [".text", ".globl _start", "_start:"]
    for r in range(1, 32):
        if r == 2:
            continue
        lines.append(random_li(rng, r))
    ops = ["beq", "bne", "blt", "bge", "bltu", "bgeu"]
    for i in range(n):
        op = rng.choice(ops)
        dest = rng.randint(3, 30)
        a = rng.randint(1, 30)
        b = rng.randint(1, 30)
        lines += [
            f"    li x{dest}, 0",
            f"    {op} x{a}, x{b}, T{i}",
            f"    addi x{dest}, x0, 1",
            f"    j E{i}",
            f"T{i}:",
            f"    addi x{dest}, x0, 2",
            f"E{i}:",
        ]
    lines += ["    li a0, 0", "    li a7, 93", "    ecall"]
    return "\n".join(lines) + "\n"


def gen_jump(rng: random.Random, n: int) -> str:
    lines = [".text", ".globl _start", "_start:"]
    for i in range(n):
        dest = rng.randint(3, 30)
        ret = rng.randint(3, 30)
        lines += [
            f"    li x{dest}, 0",
            f"    jal x{ret}, S{i}",
            f"    addi x{dest}, x0, 1",
            f"    j J{i}",
            f"S{i}:",
            f"    addi x{dest}, x0, 2",
            f"    jr x{ret}",
            f"J{i}:",
            f"    mv x{dest}, x{ret}",
        ]
    lines += ["    li a0, 0", "    li a7, 93", "    ecall"]
    return "\n".join(lines) + "\n"



def gen_c(rng: random.Random, n: int) -> str:
    lines = [".text", ".globl _start", "_start:"]
    for r in range(1, 32):
        if r == 2:
            continue
        lines.append(random_li(rng, r))
    lines.append("    li x15, 0x12000")
    c_rd = [8, 9, 10, 11, 12, 13, 14]
    c_all = list(range(1, 32))
    for i in range(n):
        kind = rng.random()
        if kind < 0.32:
            op = rng.choice(["c.li", "c.addi", "c.andi"])
            rd = rng.choice(c_all)
            if op == "c.andi":
                rd = rng.choice(c_rd)
            imm = rng.choice([-32, 31, rng.randint(-32, 31)])
            lines.append(f"    {op} x{rd}, {imm}")
        elif kind < 0.44:
            op = rng.choice(["c.slli", "c.srli", "c.srai"])
            rd = rng.choice(c_all)
            if op != "c.slli":
                rd = rng.choice(c_rd)
            lines.append(f"    {op} x{rd}, {rng.randint(0, 31)}")
        elif kind < 0.55:
            rd = rng.choice(c_all)
            rs = rng.choice(c_all)
            if rd == 0 or rs == 0:
                continue
            if rng.random() < 0.5:
                lines.append(f"    c.mv x{rd}, x{rs}")
            else:
                lines.append(f"    c.add x{rd}, x{rs}")
        elif kind < 0.65:
            rd = rng.choice(c_rd)
            rs = rng.choice(c_rd)
            lines.append(f"    {rng.choice(['c.sub', 'c.xor', 'c.or', 'c.and'])} x{rd}, x{rs}")
        elif kind < 0.70:
            rd = rng.choice(c_all)
            if rd == 0 or rd == 2:
                continue
            lines.append(f"    c.lui x{rd}, {rng.choice([0x1000, 0x2000, 0x1F000])}")
        elif kind < 0.77:
            rd = rng.choice(c_rd)
            off = rng.randrange(0, 128, 4)
            lines.append(f"    c.lw x{rd}, {off}(x15)")
        elif kind < 0.82:
            rs = rng.choice(c_rd)
            off = rng.randrange(0, 128, 4)
            lines.append(f"    c.sw x{rs}, {off}(x15)")
        elif kind < 0.87:
            rd = rng.choice(c_all)
            if rd == 0:
                continue
            off = rng.choice([0, 4, 8, 12])
            lines.append(f"    c.lwsp x{rd}, {off}(sp)")
        elif kind < 0.92:
            rs = rng.choice(c_all)
            if rs == 0:
                continue
            off = rng.choice([0, 4, 8, 12])
            lines.append(f"    c.swsp x{rs}, {off}(sp)")
        elif kind < 0.94:
            lines.append("    c.nop")
        elif kind < 0.97:
            rd = rng.choice(c_rd)
            off = rng.randrange(4, 1024, 4)
            lines.append(f"    c.addi4spn x{rd}, sp, {off}")
        else:
            lines.append("    c.addi16sp -16")
            lines.append("    c.addi16sp 16")
    # Short forward branches/jumps with nearby labels.
    for i in range(8):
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
    lines += ["    li a0, 0", "    li a7, 93", "    ecall"]
    return "\n".join(lines) + "\n"


def gen_amo(rng: random.Random, n: int) -> str:
    lines = [".text", ".globl _start", "_start:", "    li x15, 0x12000"]
    for r in range(1, 32):
        if r == 2 or r == 15:
            continue
        lines.append(random_li(rng, r))
    lines.append("    sw x1, 0(x15)")
    ops = ["amoadd.w", "amoswap.w", "amoxor.w", "amoand.w", "amoor.w",
           "amomax.w", "amomin.w", "amomaxu.w", "amominu.w"]
    for _ in range(n):
        op = rng.choice(ops)
        rd = rng.choice([r for r in range(1, 31) if r != 15])
        rs = rng.choice([r for r in range(1, 31) if r != 15])
        lines.append(f"    {op} x{rd}, x{rs}, (x15)")
    lines += [
        "    lr.w x10, (x15)",
        "    addi x11, x10, 1",
        "    sc.w x12, x11, (x15)",
        "    sc.w x13, x11, (x15)",
        "    lw x14, 0(x15)",
        "    li a0, 0",
        "    li a7, 93",
        "    ecall",
    ]
    return "\n".join(lines) + "\n"

GENS = {"alu": gen_alu, "mem": gen_mem, "branch": gen_branch, "jump": gen_jump, "c": gen_c, "amo": gen_amo}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=20)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--kind", choices=sorted(GENS) + ["all"], default="all")
    ap.add_argument("--n", type=int, default=200, help="instructions per program")
    ap.add_argument("--ticks", type=int, default=60)
    ap.add_argument("--max-steps", type=int, default=200000)
    ap.add_argument("--stop", action="store_true", help="stop at first failure")
    args = ap.parse_args()
    run_tests.ensure_tools(False)
    fuzz_dir = ROOT / "build" / "fuzz"
    fuzz_dir.mkdir(parents=True, exist_ok=True)
    kinds = list(GENS) if args.kind == "all" else [args.kind]
    ns = SimpleNamespace(ticks=args.ticks, max_steps=args.max_steps, no_build=True, keep=True)
    total = 0
    passed = 0
    failed = []
    for i in range(args.count):
        kind = kinds[i % len(kinds)]
        seed = args.seed + i
        rng = random.Random(seed)
        source = GENS[kind](rng, args.n)
        path = fuzz_dir / f"fuzz_{kind}_{seed}.S"
        path.write_text(source, encoding="utf-8")
        total += 1
        try:
            ok = run_tests.run_one(path, ns)
        except Exception as exc:
            print(f"  ERROR: {exc}")
            ok = False
        if ok:
            passed += 1
        else:
            failed.append(str(path))
            if args.stop:
                break
    print(f"\nfuzz: {passed}/{total} passed")
    if failed:
        print("failed:")
        for f in failed:
            print(" ", f)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
