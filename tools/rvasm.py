#!/usr/bin/env python3
"""Tiny RV32IM assembler + ELF32 writer for RISCVonKN.

Supported: core RV32I and M instructions, labels, common pseudo-instructions,
.byte/.half/.word/.asciz/.ascii/.space/.align/.org/.equ/.section.

The output is a normal ELF32 little-endian RISC-V executable with one PT_LOAD
segment based at 0x10000.  Tools/mkcase.py converts the segment into a NekoC
list image.  The same ELF is used by ref/ref.go as the independent oracle.
"""
from __future__ import annotations

import argparse
import json
import re
import struct
import sys
from dataclasses import dataclass, field

BASE = 0x10000
RV64 = False
REG_ALIASES = {
    "zero": 0, "ra": 1, "sp": 2, "gp": 3, "tp": 4,
    "t0": 5, "t1": 6, "t2": 7,
    "s0": 8, "fp": 8, "s1": 9,
    "a0": 10, "a1": 11, "a2": 12, "a3": 13, "a4": 14, "a5": 15,
    "a6": 16, "a7": 17,
    "s2": 18, "s3": 19, "s4": 20, "s5": 21, "s6": 22, "s7": 23,
    "s8": 24, "s9": 25, "s10": 26, "s11": 27,
    "t3": 28, "t4": 29, "t5": 30, "t6": 31,
}


def reg(name: str) -> int:
    name = name.strip().lower()
    if name.startswith("x") and name[1:].isdigit():
        n = int(name[1:])
        if 0 <= n < 32:
            return n
    if name in REG_ALIASES:
        return REG_ALIASES[name]
    raise ValueError(f"bad register: {name}")


def sign(value: int, bits: int) -> int:
    mask = (1 << bits) - 1
    value &= mask
    if value & (1 << (bits - 1)):
        value -= 1 << bits
    return value


def hi20(value: int) -> int:
    return ((value + 0x800) >> 12) & 0xFFFFF


def lo12(value: int) -> int:
    return sign(value, 12)


def split_operands(text: str) -> list[str]:
    out: list[str] = []
    cur = ""
    depth = 0
    in_str = False
    quote = ""
    for ch in text:
        if in_str:
            cur += ch
            if ch == quote:
                in_str = False
            continue
        if ch in "\"'":
            in_str = True
            quote = ch
            cur += ch
        elif ch == "(":
            depth += 1
            cur += ch
        elif ch == ")":
            depth -= 1
            cur += ch
        elif ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


class Symbols(dict):
    def resolve(self, expr: str) -> int:
        return eval_expr(expr, self)


def eval_expr(expr: str, symbols: dict) -> int:
    text = expr.strip()
    if not text:
        raise ValueError("empty expression")
    # ELF-style %hi/%lo functions.
    text = re.sub(r"%hi\s*\(", "hi20(", text)
    text = re.sub(r"%lo\s*\(", "lo12(", text)
    env = {
        "hi20": hi20,
        "lo12": lo12,
        "sign": sign,
        "__builtins__": {},
    }
    env.update(symbols)
    try:
        return int(eval(text, env, {}))
    except NameError as exc:
        raise KeyError(str(exc)) from exc
    except Exception as exc:
        raise ValueError(f"cannot evaluate {expr!r}: {exc}") from exc


@dataclass
class Item:
    line: int
    kind: str                  # label, instr, data
    text: str = ""
    args: list[str] = field(default_factory=list)
    size: int = 0
    addr: int = 0              # absolute address (base included)
    name: str = ""
    data: bytes = b""


def parse_string(text: str) -> bytes:
    text = text.strip()
    if len(text) < 2 or text[0] not in "\"'" or text[-1] != text[0]:
        raise ValueError(f"bad string literal: {text}")
    body = text[1:-1]
    out = bytearray()
    i = 0
    escapes = {"n": 10, "t": 9, "r": 13, "0": 0, "\\": 92, "\"": 34, "'": 39}
    while i < len(body):
        ch = body[i]
        if ch == "\\":
            i += 1
            if i >= len(body):
                raise ValueError("trailing backslash")
            ch = body[i]
            if ch == "x":
                out.append(int(body[i + 1:i + 3], 16))
                i += 2
            elif ch in escapes:
                out.append(escapes[ch])
            elif ch.isdigit():
                j = i
                while j < len(body) and body[j].isdigit() and j < i + 3:
                    j += 1
                out.append(int(body[i:j], 8) & 0xFF)
                i = j - 1
            else:
                out.append(ord(ch) & 0xFF)
        else:
            out.extend(ch.encode("utf-8"))
        i += 1
    return bytes(out)


def parse_line(line: str) -> tuple[str | None, str, list[str]]:
    """Return (label, mnemonic, args)."""
    label = None
    line = line.strip()
    # A label may sit before an instruction.
    m = re.match(r"^([A-Za-z_.$][\w.$]*)\s*:\s*(.*)$", line)
    if m:
        label = m.group(1)
        line = m.group(2).strip()
    if not line:
        return label, "", []
    parts = line.split(None, 1)
    mnemonic = parts[0].lower()
    rest = parts[1] if len(parts) > 1 else ""
    return label, mnemonic, split_operands(rest)


def instr_size(mnemonic: str, args: list[str], symbols: dict) -> int:
    if mnemonic.startswith("c."):
        return 2
    if mnemonic in ("la", "call", "tail"):
        return 8
    if mnemonic == "li":
        if len(args) != 2:
            return 8
        try:
            v = eval_expr(args[1], symbols)
            if RV64:
                if -2048 <= v <= 2047:
                    return 4
                if -(1 << 31) <= v <= (1 << 31) - 1:
                    return 8
                raise ValueError("RV64 li needs a signed 32-bit value; use .dword + ld")
            return 4 if -2048 <= v <= 2047 else 8
        except Exception:
            return 8
    return 4


def encode_r(funct7: int, rs2: int, rs1: int, funct3: int, rd: int, opcode: int) -> int:
    return ((funct7 & 0x7F) << 25) | ((rs2 & 31) << 20) | ((rs1 & 31) << 15) | ((funct3 & 7) << 12) | ((rd & 31) << 7) | (opcode & 0x7F)


def encode_i(imm: int, rs1: int, funct3: int, rd: int, opcode: int) -> int:
    if not -2048 <= imm <= 2047:
        raise ValueError(f"I-immediate out of range: {imm}")
    return ((imm & 0xFFF) << 20) | ((rs1 & 31) << 15) | ((funct3 & 7) << 12) | ((rd & 31) << 7) | (opcode & 0x7F)


def encode_s(imm: int, rs2: int, rs1: int, funct3: int, opcode: int) -> int:
    if not -2048 <= imm <= 2047:
        raise ValueError(f"S-immediate out of range: {imm}")
    u = imm & 0xFFF
    return ((u >> 5) << 25) | ((rs2 & 31) << 20) | ((rs1 & 31) << 15) | ((funct3 & 7) << 12) | ((u & 31) << 7) | (opcode & 0x7F)


def encode_b(imm: int, rs2: int, rs1: int, funct3: int, opcode: int = 0x63) -> int:
    if imm & 1:
        raise ValueError(f"branch offset not 2-byte aligned: {imm}")
    if not -(1 << 12) <= imm <= (1 << 12) - 2:
        raise ValueError(f"branch offset out of range: {imm}")
    u = imm & 0x1FFF
    return (((u >> 12) & 1) << 31) | (((u >> 5) & 0x3F) << 25) | ((rs2 & 31) << 20) | ((rs1 & 31) << 15) | ((funct3 & 7) << 12) | (((u >> 1) & 0xF) << 8) | (((u >> 11) & 1) << 7) | (opcode & 0x7F)


def encode_u(imm20: int, rd: int, opcode: int) -> int:
    return ((imm20 & 0xFFFFF) << 12) | ((rd & 31) << 7) | (opcode & 0x7F)


def encode_j(imm: int, rd: int, opcode: int = 0x6F) -> int:
    if imm & 1:
        raise ValueError(f"jump offset not 2-byte aligned: {imm}")
    if not -(1 << 20) <= imm <= (1 << 20) - 2:
        raise ValueError(f"jump offset out of range: {imm}")
    u = imm & 0x1FFFFF
    return (((u >> 20) & 1) << 31) | (((u >> 1) & 0x3FF) << 21) | (((u >> 11) & 1) << 20) | (((u >> 12) & 0xFF) << 12) | ((rd & 31) << 7) | (opcode & 0x7F)



CSR_NAMES = {
    "cycle": 0xc00, "time": 0xc01, "instret": 0xc02,
    "cycleh": 0xc80, "timeh": 0xc81, "instreth": 0xc82,
    "mvendorid": 0xf11, "marchid": 0xf12, "mimpid": 0xf13, "mhartid": 0xf14,
}


def csr_num(text: str) -> int:
    text = text.strip()
    if text in CSR_NAMES:
        return CSR_NAMES[text]
    return eval_expr(text, {})


R_OPS = {
    "add": (0x00, 0), "sub": (0x20, 0), "sll": (0x00, 1), "slt": (0x00, 2),
    "sltu": (0x00, 3), "xor": (0x00, 4), "srl": (0x00, 5), "sra": (0x20, 5),
    "or": (0x00, 6), "and": (0x00, 7),
    "mul": (0x01, 0), "mulh": (0x01, 1), "mulhsu": (0x01, 2), "mulhu": (0x01, 3),
    "div": (0x01, 4), "divu": (0x01, 5), "rem": (0x01, 6), "remu": (0x01, 7),
}
I_OPS = {"addi": 0, "slti": 2, "sltiu": 3, "xori": 4, "ori": 6, "andi": 7}
LOAD_OPS = {"lb": 0, "lh": 1, "lw": 2, "ld": 3, "lbu": 4, "lhu": 5, "lwu": 6}
STORE_OPS = {"sb": 0, "sh": 1, "sw": 2, "sd": 3}
BR_OPS = {"beq": 0, "bne": 1, "blt": 4, "bge": 5, "bltu": 6, "bgeu": 7}



AMO_FUNCT5 = {
    "amoswap": 1, "amoadd": 0, "amoxor": 4, "amoand": 12,
    "amoor": 8, "amomin": 16, "amomax": 20, "amominu": 24, "amomaxu": 28,
}


def encode_amo(funct5: int, aq: int, rl: int, rs2: int, rs1: int, rd: int, f3: int) -> int:
    return ((funct5 & 31) << 27) | ((aq & 1) << 26) | ((rl & 1) << 25) | ((rs2 & 31) << 20) | ((rs1 & 31) << 15) | ((f3 & 7) << 12) | ((rd & 31) << 7) | 0x2f


def mem_operand(text: str) -> tuple[str, str]:
    m = re.match(r"^(.*?)\(\s*([^()]+)\s*\)$", text.strip())
    if not m:
        raise ValueError(f"expected offset(base): {text}")
    off = m.group(1).strip() or "0"
    return off, m.group(2).strip()


def creg3(n: int) -> int:
    if 8 <= n <= 15:
        return n - 8
    raise ValueError(f"compressed register must be x8..x15, got x{n}")


def cj_bits(off: int) -> int:
    if off & 1:
        raise ValueError("C.J offset must be even")
    if not -2048 <= off <= 2046:
        raise ValueError(f"C.J offset out of range: {off}")
    u = off & 0x1FFF
    return (((u >> 11) & 1) << 12) | (((u >> 4) & 1) << 11) | (((u >> 8) & 3) << 9) | (((u >> 10) & 1) << 8) | (((u >> 6) & 1) << 7) | (((u >> 7) & 1) << 6) | (((u >> 1) & 7) << 3) | (((u >> 5) & 1) << 2)


def cb_bits(off: int) -> int:
    if off & 1:
        raise ValueError("C.B offset must be even")
    if not -256 <= off <= 254:
        raise ValueError(f"C.B offset out of range: {off}")
    u = off & 0x1FF
    return (((u >> 8) & 1) << 12) | (((u >> 3) & 3) << 10) | (((u >> 6) & 3) << 5) | (((u >> 1) & 3) << 3) | (((u >> 5) & 1) << 2)


def c_imm6(value: int) -> int:
    if not -32 <= value <= 31:
        raise ValueError(f"C immediate out of range: {value}")
    u = value & 0x3F
    return (((u >> 5) & 1) << 12) | ((u & 31) << 2)


def assemble_line(item: Item, symbols: dict, out: bytearray) -> None:
    mnemonic = item.text
    args = item.args
    pc = item.addr

    if mnemonic.startswith("c."):
        if mnemonic == "c.nop":
            out += struct.pack("<H", 0x0001)
            return
        if mnemonic == "c.ebreak":
            out += struct.pack("<H", 0x9002)
            return
        if mnemonic == "c.addi":
            rd, v = reg(args[0]), eval_expr(args[1], symbols)
            out += struct.pack("<H", (0 << 13) | c_imm6(v) | (rd << 7) | 1)
            return
        if mnemonic == "c.addiw":
            if not RV64:
                raise ValueError("c.addiw requires --rv64")
            rd, v = reg(args[0]), eval_expr(args[1], symbols)
            if rd == 0:
                raise ValueError("c.addiw requires rd != x0")
            out += struct.pack("<H", (1 << 13) | c_imm6(v) | (rd << 7) | 1)
            return
        if mnemonic == "c.li":
            rd, v = reg(args[0]), eval_expr(args[1], symbols)
            out += struct.pack("<H", (2 << 13) | c_imm6(v) | (rd << 7) | 1)
            return
        if mnemonic == "c.lui":
            rd, v = reg(args[0]), eval_expr(args[1], symbols)
            if rd == 0 or rd == 2:
                raise ValueError("c.lui requires rd != x0/x2")
            if v & 0xFFF:
                raise ValueError("c.lui immediate must have zero low 12 bits")
            hi = v & 0x3FFFF
            if hi == 0:
                raise ValueError("c.lui immediate is zero")
            out += struct.pack("<H", (3 << 13) | (((hi >> 17) & 1) << 12) | (((hi >> 12) & 31) << 2) | (rd << 7) | 1)
            return
        if mnemonic == "c.addi16sp":
            v = eval_expr(args[0], symbols)
            if v % 16 != 0 or not -512 <= v <= 496:
                raise ValueError(f"c.addi16sp immediate out of range: {v}")
            u = v & 0x3FF
            bits = (((u >> 9) & 1) << 12) | (((u >> 4) & 1) << 6) | (((u >> 6) & 1) << 5) | (((u >> 7) & 3) << 3) | (((u >> 5) & 1) << 2)
            out += struct.pack("<H", (3 << 13) | bits | (2 << 7) | 1)
            return
        if mnemonic == "c.addi4spn":
            rd = reg(args[0])
            v = eval_expr(args[-1], symbols)
            if v % 4 != 0 or not 4 <= v <= 1020:
                raise ValueError(f"c.addi4spn immediate out of range: {v}")
            u = v & 0x3FF
            bits = (((u >> 4) & 3) << 11) | (((u >> 6) & 15) << 7) | (((u >> 2) & 1) << 6) | (((u >> 3) & 1) << 5)
            out += struct.pack("<H", bits | (creg3(rd) << 2) | 0)
            return
        if mnemonic in ("c.slli", "c.srli", "c.srai"):
            if mnemonic == "c.slli":
                rd, v = reg(args[0]), eval_expr(args[1], symbols)
                if not 0 <= v <= (63 if RV64 else 31):
                    raise ValueError("c.slli shamt out of range")
                out += struct.pack("<H", (0 << 13) | (((v >> 5) & 1) << 12) | ((v & 31) << 2) | (rd << 7) | 2)
            else:
                rd, v = reg(args[0]), eval_expr(args[1], symbols)
                if not 0 <= v <= (63 if RV64 else 31):
                    raise ValueError("c shift shamt out of range")
                f2 = 0 if mnemonic == "c.srli" else 1
                out += struct.pack("<H", (4 << 13) | (f2 << 10) | (((v >> 5) & 1) << 12) | ((v & 31) << 2) | (creg3(rd) << 7) | 1)
            return
        if mnemonic == "c.andi":
            rd, v = reg(args[0]), eval_expr(args[1], symbols)
            if not -32 <= v <= 31:
                raise ValueError("c.andi immediate out of range")
            out += struct.pack("<H", (4 << 13) | (2 << 10) | c_imm6(v) | (creg3(rd) << 7) | 1)
            return
        if mnemonic in ("c.sub", "c.xor", "c.or", "c.and"):
            rd, rs = reg(args[0]), reg(args[1])
            f = {"c.sub": 0, "c.xor": 1, "c.or": 2, "c.and": 3}[mnemonic]
            out += struct.pack("<H", (4 << 13) | (3 << 10) | (creg3(rd) << 7) | (f << 5) | (creg3(rs) << 2) | 1)
            return
        if mnemonic in ("c.subw", "c.addw"):
            if not RV64:
                raise ValueError(f"{mnemonic} requires --rv64")
            rd, rs = reg(args[0]), reg(args[1])
            f = 0 if mnemonic == "c.subw" else 1
            out += struct.pack("<H", (4 << 13) | (3 << 10) | (1 << 12) | (creg3(rd) << 7) | (f << 5) | (creg3(rs) << 2) | 1)
            return
        if mnemonic in ("c.mv", "c.add"):
            rd, rs = reg(args[0]), reg(args[1])
            if rd == 0 or rs == 0:
                raise ValueError(f"{mnemonic} requires nonzero registers")
            bit12 = 0 if mnemonic == "c.mv" else 1
            out += struct.pack("<H", (4 << 13) | (bit12 << 12) | (rd << 7) | (rs << 2) | 2)
            return
        if mnemonic == "c.jr":
            rs = reg(args[0])
            if rs == 0:
                raise ValueError("c.jr cannot use x0")
            out += struct.pack("<H", (4 << 13) | (rs << 7) | 2)
            return
        if mnemonic == "c.jalr":
            rs = reg(args[0])
            if rs == 0:
                raise ValueError("c.jalr cannot use x0")
            out += struct.pack("<H", (4 << 13) | (1 << 12) | (rs << 7) | 2)
            return
        if mnemonic in ("c.j", "c.jal"):
            if mnemonic == "c.jal" and RV64:
                raise ValueError("RV64 has no C.JAL; use C.ADDIW/32-bit JAL")
            target = eval_expr(args[0], symbols)
            bits = cj_bits(target - pc)
            f3 = 5 if mnemonic == "c.j" else 1
            out += struct.pack("<H", (f3 << 13) | bits | 1)
            return
        if mnemonic in ("c.beqz", "c.bnez"):
            rs, target = reg(args[0]), eval_expr(args[1], symbols)
            bits = cb_bits(target - pc)
            f3 = 6 if mnemonic == "c.beqz" else 7
            out += struct.pack("<H", (f3 << 13) | bits | (creg3(rs) << 7) | 1)
            return
        if mnemonic in ("c.lw", "c.sw", "c.ld", "c.sd"):
            if mnemonic in ("c.lw", "c.ld"):
                rd, mem = reg(args[0]), args[1]
            else:
                rs, mem = reg(args[0]), args[1]
            off, base = mem_operand(mem)
            offv = eval_expr(off, symbols)
            if mnemonic in ("c.lw", "c.sw"):
                if offv % 4 != 0 or not 0 <= offv <= 124:
                    raise ValueError(f"{mnemonic} offset out of range: {offv}")
                u = offv & 0x7F
                bits = (((u >> 3) & 7) << 10) | (((u >> 2) & 1) << 6) | (((u >> 6) & 1) << 5)
                f3 = 2 if mnemonic == "c.lw" else 6
            else:
                if not RV64:
                    raise ValueError(f"{mnemonic} requires --rv64")
                if offv % 8 != 0 or not 0 <= offv <= 248:
                    raise ValueError(f"{mnemonic} offset out of range: {offv}")
                u = offv & 0xFF
                bits = (((u >> 3) & 7) << 10) | (((u >> 6) & 3) << 5)
                f3 = 3 if mnemonic == "c.ld" else 7
            if mnemonic in ("c.lw", "c.ld"):
                out += struct.pack("<H", (f3 << 13) | bits | (creg3(reg(base)) << 7) | (creg3(rd) << 2) | 0)
            else:
                out += struct.pack("<H", (f3 << 13) | bits | (creg3(reg(base)) << 7) | (creg3(rs) << 2) | 0)
            return
        if mnemonic in ("c.lwsp", "c.swsp", "c.ldsp", "c.sdsp"):
            if mnemonic in ("c.lwsp", "c.ldsp"):
                rd = reg(args[0])
                if rd == 0:
                    raise ValueError(f"{mnemonic} requires rd != x0")
            else:
                rs = reg(args[0])
            mem = args[1]
            off, base = mem_operand(mem) if "(" in mem else (mem, "sp")
            if reg(base) != 2:
                raise ValueError(f"{mnemonic} requires sp base")
            offv = eval_expr(off, symbols)
            if mnemonic in ("c.lwsp", "c.swsp"):
                if offv % 4 != 0:
                    raise ValueError(f"{mnemonic} offset must be a multiple of 4")
                if not 0 <= offv <= 252:
                    raise ValueError(f"{mnemonic} offset out of range")
                u = offv & 0xFF
                if mnemonic == "c.lwsp":
                    bits = (((u >> 5) & 1) << 12) | (((u >> 2) & 7) << 4) | (((u >> 6) & 3) << 2)
                    out += struct.pack("<H", (2 << 13) | bits | (rd << 7) | 2)
                else:
                    bits = (((u >> 2) & 15) << 9) | (((u >> 6) & 3) << 7)
                    out += struct.pack("<H", (6 << 13) | bits | (rs << 2) | 2)
            else:
                if not RV64:
                    raise ValueError(f"{mnemonic} requires --rv64")
                if offv % 8 != 0:
                    raise ValueError(f"{mnemonic} offset must be a multiple of 8")
                if not 0 <= offv <= 504:
                    raise ValueError(f"{mnemonic} offset out of range")
                u = offv & 0x1FF
                if mnemonic == "c.ldsp":
                    bits = (((u >> 5) & 1) << 12) | (((u >> 3) & 3) << 5) | (((u >> 6) & 7) << 2)
                    out += struct.pack("<H", (3 << 13) | bits | (rd << 7) | 2)
                else:
                    bits = (((u >> 3) & 7) << 10) | (((u >> 6) & 7) << 7)
                    out += struct.pack("<H", (7 << 13) | bits | (rs << 2) | 2)
            return
        raise ValueError(f"unknown compressed mnemonic: {mnemonic}")

    if mnemonic == "li":
        rd, expr = reg(args[0]), args[1]
        value = eval_expr(expr, symbols)
        if item.size == 4:
            out += struct.pack("<I", encode_i(sign(value, 12), 0, 0, rd, 0x13))
        elif RV64:
            h = hi20(value)
            l = lo12(value)
            out += struct.pack("<I", encode_u(h, rd, 0x37))
            out += struct.pack("<I", encode_i(l, rd, 0, rd, 0x1b))
        else:
            h = hi20(value)
            l = lo12(value)
            out += struct.pack("<I", encode_u(h, rd, 0x37))
            out += struct.pack("<I", encode_i(l, rd, 0, rd, 0x13))
        return
    if mnemonic == "la":
        rd, expr = reg(args[0]), args[1]
        target = eval_expr(expr, symbols)
        delta = target - pc
        h = hi20(delta)
        l = lo12(delta - (h << 12))
        out += struct.pack("<I", encode_u(h, rd, 0x17))
        out += struct.pack("<I", encode_i(l, rd, 0, rd, 0x13))
        return
    if mnemonic in ("call", "tail"):
        target = eval_expr(args[0], symbols)
        rd = 1 if mnemonic == "call" else 0
        delta = target - pc
        h = hi20(delta)
        l = lo12(delta - (h << 12))
        out += struct.pack("<I", encode_u(h, rd, 0x17))
        out += struct.pack("<I", encode_i(l, rd, 0, rd, 0x67))
        return
    if mnemonic == "nop":
        out += struct.pack("<I", encode_i(0, 0, 0, 0, 0x13))
        return
    if mnemonic == "mv":
        out += struct.pack("<I", encode_i(0, reg(args[1]), 0, reg(args[0]), 0x13))
        return
    if mnemonic == "not":
        out += struct.pack("<I", encode_i(-1, reg(args[1]), 4, reg(args[0]), 0x13))
        return
    if mnemonic == "neg":
        out += struct.pack("<I", encode_r(0x20, reg(args[1]), 0, 0, reg(args[0]), 0x33))
        return
    if mnemonic == "seqz":
        out += struct.pack("<I", encode_i(1, reg(args[1]), 3, reg(args[0]), 0x13))
        return
    if mnemonic == "snez":
        out += struct.pack("<I", encode_r(0, reg(args[1]), 0, 3, reg(args[0]), 0x33))
        return
    if mnemonic == "sltz":
        out += struct.pack("<I", encode_r(0, 0, reg(args[1]), 2, reg(args[0]), 0x33))
        return
    if mnemonic == "sgtz":
        out += struct.pack("<I", encode_r(0, reg(args[1]), 0, 2, reg(args[0]), 0x33))
        return
    if mnemonic in ("j", "jr", "ret"):
        if mnemonic == "j":
            out += struct.pack("<I", encode_j(eval_expr(args[0], symbols) - pc, 0))
        elif mnemonic == "jr":
            out += struct.pack("<I", encode_i(0, reg(args[0]), 0, 0, 0x67))
        else:
            out += struct.pack("<I", encode_i(0, 1, 0, 0, 0x67))
        return
    if mnemonic in ("beqz", "bnez", "bltz", "bgez", "blez", "bgtz"):
        rs, expr = args[0], args[1]
        table = {"beqz": ("beq", "zero"), "bnez": ("bne", "zero"), "bltz": ("blt", "zero"),
                 "bgez": ("bge", "zero"), "blez": ("bge", "zero"), "bgtz": ("blt", "zero")}
        op, other = table[mnemonic]
        if mnemonic in ("blez", "bgtz"):
            rs, other = other, rs
        target = eval_expr(expr, symbols)
        out += struct.pack("<I", encode_b(target - pc, reg(other), reg(rs), BR_OPS[op]))
        return
    if mnemonic == "lui":
        out += struct.pack("<I", encode_u(eval_expr(args[1], symbols), reg(args[0]), 0x37))
        return
    if mnemonic == "auipc":
        out += struct.pack("<I", encode_u(eval_expr(args[1], symbols), reg(args[0]), 0x17))
        return
    if mnemonic == "jal":
        if len(args) == 1:
            rd, expr = 1, args[0]
        else:
            rd, expr = reg(args[0]), args[1]
        out += struct.pack("<I", encode_j(eval_expr(expr, symbols) - pc, rd))
        return
    if mnemonic == "jalr":
        if len(args) == 1:
            rd, rs1, expr = 1, reg(args[0]), "0"
        elif "(" in args[1]:
            rd = reg(args[0])
            off, base = mem_operand(args[1])
            out += struct.pack("<I", encode_i(eval_expr(off, symbols), reg(base), 0, rd, 0x67))
            return
        elif len(args) == 2:
            rd, rs1, expr = reg(args[0]), reg(args[1]), "0"
        else:
            rd, rs1, expr = reg(args[0]), reg(args[1]), args[2]
        out += struct.pack("<I", encode_i(eval_expr(expr, symbols), rs1, 0, rd, 0x67))
        return
    if mnemonic in R_OPS:
        f7, f3 = R_OPS[mnemonic]
        out += struct.pack("<I", encode_r(f7, reg(args[2]), reg(args[1]), f3, reg(args[0]), 0x33))
        return
    if mnemonic in I_OPS:
        out += struct.pack("<I", encode_i(eval_expr(args[2], symbols), reg(args[1]), I_OPS[mnemonic], reg(args[0]), 0x13))
        return
    if mnemonic in ("slli", "srli", "srai"):
        sh = eval_expr(args[2], symbols) & (63 if RV64 else 31)
        f3 = {"slli": 1, "srli": 5, "srai": 5}[mnemonic]
        f7 = 0x20 if mnemonic == "srai" else 0
        out += struct.pack("<I", encode_i((f7 << 5) | sh, reg(args[1]), f3, reg(args[0]), 0x13))
        return
    if mnemonic in ("addiw", "slliw", "srliw", "sraiw"):
        rd, rs1 = reg(args[0]), reg(args[1])
        if mnemonic == "addiw":
            out += struct.pack("<I", encode_i(eval_expr(args[2], symbols), rs1, 0, rd, 0x1b))
        else:
            sh = eval_expr(args[2], symbols)
            if not 0 <= sh <= 31:
                raise ValueError(f"{mnemonic} shamt out of range")
            f3 = 1 if mnemonic == "slliw" else 5
            f7 = 0x20 if mnemonic == "sraiw" else 0
            out += struct.pack("<I", encode_i((f7 << 5) | sh, rs1, f3, rd, 0x1b))
        return
    if mnemonic in ("addw", "subw", "sllw", "srlw", "sraw"):
        f7 = 0x20 if mnemonic in ("subw", "sraw") else 0
        f3 = {"addw": 0, "subw": 0, "sllw": 1, "srlw": 5, "sraw": 5}[mnemonic]
        out += struct.pack("<I", encode_r(f7, reg(args[2]), reg(args[1]), f3, reg(args[0]), 0x3b))
        return
    if mnemonic in ("mulw", "divw", "divuw", "remw", "remuw"):
        f3 = {"mulw": 0, "divw": 4, "divuw": 5, "remw": 6, "remuw": 7}[mnemonic]
        out += struct.pack("<I", encode_r(1, reg(args[2]), reg(args[1]), f3, reg(args[0]), 0x3b))
        return
    if mnemonic in LOAD_OPS:
        off, base = mem_operand(args[1])
        out += struct.pack("<I", encode_i(eval_expr(off, symbols), reg(base), LOAD_OPS[mnemonic], reg(args[0]), 0x03))
        return
    if mnemonic in STORE_OPS:
        off, base = mem_operand(args[1])
        out += struct.pack("<I", encode_s(eval_expr(off, symbols), reg(args[0]), reg(base), STORE_OPS[mnemonic], 0x23))
        return
    if mnemonic in BR_OPS:
        target = eval_expr(args[2], symbols)
        out += struct.pack("<I", encode_b(target - pc, reg(args[1]), reg(args[0]), BR_OPS[mnemonic]))
        return
    if mnemonic in ("csrrw", "csrrs", "csrrc"):
        rd, csr, rs1 = reg(args[0]), csr_num(args[1]), reg(args[2])
        f3 = {"csrrw": 1, "csrrs": 2, "csrrc": 3}[mnemonic]
        out += struct.pack("<I", encode_i(sign(csr, 12), rs1, f3, rd, 0x73))
        return
    if mnemonic in ("csrrwi", "csrrsi", "csrrci"):
        rd, csr, zimm = reg(args[0]), csr_num(args[1]), eval_expr(args[2], symbols) & 31
        f3 = {"csrrwi": 5, "csrrsi": 6, "csrrci": 7}[mnemonic]
        out += struct.pack("<I", encode_i(sign(csr, 12), zimm, f3, rd, 0x73))
        return
    if mnemonic == "csrr":
        rd, csr = reg(args[0]), csr_num(args[1])
        out += struct.pack("<I", encode_i(sign(csr, 12), 0, 2, rd, 0x73))
        return
    if mnemonic in ("rdcycle", "rdtime", "rdinstret", "rdcycleh", "rdtimeh", "rdinstreth"):
        name = mnemonic[2:]
        rd = reg(args[0])
        out += struct.pack("<I", encode_i(sign(CSR_NAMES[name], 12), 0, 2, rd, 0x73))
        return
    atomic = mnemonic.split(".")
    if len(atomic) >= 2 and atomic[1] in ("w", "d"):
        base = atomic[0]
        fun3 = 2 if atomic[1] == "w" else 3
        if fun3 == 3 and not RV64:
            raise ValueError("RV64 atomic .d requires --rv64")
        flags = ".".join(atomic[2:])
        aq = 1 if "aq" in flags else 0
        rl = 1 if "rl" in flags else 0
        if base == "lr":
            rd = reg(args[0])
            off, rs1 = mem_operand(args[1])
            if eval_expr(off, symbols) != 0:
                raise ValueError("lr offset must be zero")
            out += struct.pack("<I", encode_amo(2, aq, rl, 0, reg(rs1), rd, fun3))
            return
        if base == "sc":
            rd, rs2 = reg(args[0]), reg(args[1])
            off, rs1 = mem_operand(args[2])
            if eval_expr(off, symbols) != 0:
                raise ValueError("sc offset must be zero")
            out += struct.pack("<I", encode_amo(3, aq, rl, rs2, reg(rs1), rd, fun3))
            return
        if base in AMO_FUNCT5:
            rd, rs2 = reg(args[0]), reg(args[1])
            off, rs1 = mem_operand(args[2])
            if eval_expr(off, symbols) != 0:
                raise ValueError("AMO offset must be zero")
            out += struct.pack("<I", encode_amo(AMO_FUNCT5[base], aq, rl, rs2, reg(rs1), rd, fun3))
            return
    if mnemonic == "fence":
        out += struct.pack("<I", 0x0FF0000F)
        return
    if mnemonic == "fence.i":
        out += struct.pack("<I", 0x0000100F)
        return
    if mnemonic == "ecall":
        out += struct.pack("<I", 0x00000073)
        return
    if mnemonic == "ebreak":
        out += struct.pack("<I", 0x00100073)
        return
    raise ValueError(f"unknown mnemonic: {mnemonic}")


def data_size(mnemonic: str, args: list[str], symbols: dict) -> int:
    if mnemonic == ".byte":
        return len(args)
    if mnemonic == ".half":
        return 2 * len(args)
    if mnemonic == ".word":
        return 4 * len(args)
    if mnemonic in (".dword", ".quad"):
        return 8 * len(args)
    if mnemonic == ".asciz":
        return sum(len(parse_string(a)) + 1 for a in args)
    if mnemonic == ".ascii":
        return sum(len(parse_string(a)) for a in args)
    if mnemonic in (".space", ".zero"):
        return eval_expr(args[0], symbols)
    raise ValueError(f"bad data directive: {mnemonic}")


def data_bytes(mnemonic: str, args: list[str], symbols: dict) -> bytes:
    out = bytearray()
    if mnemonic in (".byte", ".half", ".word", ".dword", ".quad"):
        fmt = {".byte": 1, ".half": 2, ".word": 4, ".dword": 8, ".quad": 8}[mnemonic]
        for a in args:
            v = eval_expr(a, symbols) & ((1 << (fmt * 8)) - 1)
            out += v.to_bytes(fmt, "little")
    elif mnemonic == ".asciz":
        for a in args:
            out += parse_string(a) + b"\0"
    elif mnemonic == ".ascii":
        for a in args:
            out += parse_string(a)
    elif mnemonic in (".space", ".zero"):
        count = eval_expr(args[0], symbols)
        fill = eval_expr(args[1], symbols) & 0xFF if len(args) > 1 else 0
        out += bytes([fill]) * count
    else:
        raise ValueError(f"bad data directive: {mnemonic}")
    return bytes(out)


def assemble(source: str) -> tuple[bytes, int, int, dict]:
    raw_lines = source.splitlines()
    symbols: dict[str, int] = {}
    items: list[Item] = []

    # Pass 1: assign offsets.  Pseudo sizes are stable once chosen.
    offset = 0
    for lineno, raw in enumerate(raw_lines, 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        label, mnemonic, args = parse_line(line)
        size = 0
        is_instr = False
        if mnemonic and not mnemonic.startswith("."):
            size = instr_size(mnemonic, args, symbols)
            is_instr = True
            # 32-bit instructions must be 4-byte aligned.  Insert a C.NOP
            # before the label so a label still points at the instruction.
            if size > 2 and (BASE + offset) & 3:
                pad = 4 - ((BASE + offset) & 3)
                items.append(Item(lineno, "data", ".half", ["0x0001"], size=pad, addr=BASE + offset))
                offset += pad
        if label:
            symbols[label] = BASE + offset
            items.append(Item(lineno, "label", name=label, addr=BASE + offset))
        if not mnemonic:
            continue
        if mnemonic in (".text", ".data", ".rodata", ".bss", ".globl", ".global", ".type", ".size", ".option"):
            continue
        if mnemonic in (".equ", ".set"):
            if len(args) >= 2:
                try:
                    symbols[args[0]] = eval_expr(args[1], symbols)
                except Exception:
                    pass
            continue
        if mnemonic == ".align":
            n = eval_expr(args[0], symbols)
            align = 1 << n
            pad = (-(BASE + offset)) % align
            if pad:
                items.append(Item(lineno, "data", ".space", [str(pad)], size=pad, addr=BASE + offset, data=bytes(pad)))
                offset += pad
            continue
        if mnemonic == ".balign":
            align = eval_expr(args[0], symbols)
            pad = (-(BASE + offset)) % align
            if pad:
                items.append(Item(lineno, "data", ".space", [str(pad)], size=pad, addr=BASE + offset, data=bytes(pad)))
                offset += pad
            continue
        if mnemonic == ".org":
            target = eval_expr(args[0], symbols)
            if target < BASE:
                target = BASE + target
            if target < BASE + offset:
                raise ValueError(f"line {lineno}: .org moves backwards")
            pad = target - (BASE + offset)
            if pad:
                items.append(Item(lineno, "data", ".space", [str(pad)], size=pad, addr=BASE + offset))
                offset += pad
            continue
        if mnemonic.startswith("."):
            size = data_size(mnemonic, args, symbols)
            items.append(Item(lineno, "data", mnemonic, args, size=size, addr=BASE + offset))
            offset += size
        else:
            items.append(Item(lineno, "instr", mnemonic, args, size=size, addr=BASE + offset))
            offset += size

    # Pass 2: emit.
    out = bytearray()
    for item in items:
        if item.kind == "instr":
            try:
                assemble_line(item, symbols, out)
            except Exception as exc:
                raise ValueError(f"line {item.line}: {exc}") from exc
        elif item.kind == "data":
            try:
                out += data_bytes(item.text, item.args, symbols)
            except Exception as exc:
                raise ValueError(f"line {item.line}: {exc}") from exc
    return bytes(out), symbols.get("_start", BASE), BASE, symbols


def write_elf(path: str, image: bytes, entry: int, base: int) -> None:
    image = image + b"\0" * ((-len(image)) % 4)
    phoff = 52
    e_shoff = 0
    ident = bytearray(16)
    ident[0:4] = b"\x7fELF"
    ident[4] = 1  # ELF32
    ident[5] = 1  # little endian
    ident[6] = 1  # ELF version
    header = struct.pack(
        "<16sHHIIIIIHHHHHH",
        bytes(ident), 2, 243, 1, entry, phoff, e_shoff, 0,
        52, 32, 1, 40, 0, 0,
    )
    ph = struct.pack(
        "<IIIIIIII",
        1, 0x1000, base, base, len(image), len(image), 7, 0x1000,
    )
    blob = bytearray(header + ph)
    blob += b"\0" * (0x1000 - len(blob))
    blob += image
    with open(path, "wb") as f:
        f.write(blob)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("source")
    ap.add_argument("-o", "--out", required=True, help="output ELF path")
    ap.add_argument("--manifest", help="optional JSON manifest path")
    ap.add_argument("--rv64", action="store_true", help="assemble RV64IM and write a raw image")
    args = ap.parse_args()
    global RV64
    RV64 = args.rv64
    with open(args.source, "r", encoding="utf-8") as f:
        source = f.read()
    image, entry, base, symbols = assemble(source)
    if RV64:
        with open(args.out, "wb") as f:
            f.write(image)
    else:
        write_elf(args.out, image, entry, base)
    manifest = {
        "source": args.source,
        "elf": args.out,
        "base": base,
        "entry": entry,
        "image_bytes": len(image),
        "image_words": (len(image) + 3) // 4,
        "rv64": RV64,
        "symbols": {k: v for k, v in sorted(symbols.items()) if not k.startswith(".")},
    }
    if args.manifest:
        with open(args.manifest, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
    print(f"assembled {args.source} -> {args.out} ({len(image)} bytes, entry 0x{entry:x})")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)
