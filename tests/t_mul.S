# RV32M multiply/high-multiply including signed edge cases.
.text
.globl _start
_start:
    li      x1, 0x12345678
    li      x2, 0x9abcdef0
    mul     x3, x1, x2
    mulh    x4, x1, x2
    mulhsu  x5, x1, x2
    mulhu   x6, x1, x2

    li      x7, -1
    li      x8, -1
    mul     x9, x7, x8
    mulh    x10, x7, x8
    mulhsu  x11, x7, x8
    mulhu   x12, x7, x8

    li      x13, 0x80000000
    li      x14, 0x80000000
    mul     x15, x13, x14
    mulh    x16, x13, x14
    mulhsu  x17, x13, x14
    mulhu   x18, x13, x14

    li      x19, 0x7fffffff
    mul     x20, x19, x19
    mulh    x21, x19, x19
    mulhu   x22, x19, x19
    li      x23, 0
    mulh    x24, x19, x23
    mulhsu  x25, x19, x23
    mulhu   x26, x19, x23

    li      a0, 0
    li      a7, 93
    ecall
