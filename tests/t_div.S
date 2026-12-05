# RV32M division/remainder, including zero divisors and signed overflow.
.text
.globl _start
_start:
    li      x1, 20
    li      x2, 6
    div     x3, x1, x2
    divu    x4, x1, x2
    rem     x5, x1, x2
    remu    x6, x1, x2

    li      x7, -20
    div     x8, x7, x2
    divu    x9, x7, x2
    rem     x10, x7, x2
    remu    x11, x7, x2

    div     x12, x2, x7
    rem     x13, x2, x7

    li      x14, -1
    li      x15, 0
    div     x16, x14, x15
    divu    x17, x14, x15
    rem     x18, x14, x15
    remu    x19, x14, x15

    li      x20, 0x80000000
    li      x21, -1
    div     x22, x20, x21
    rem     x23, x20, x21
    divu    x24, x20, x21
    remu    x25, x20, x21

    li      x26, 0x7fffffff
    div     x27, x26, x21
    rem     x28, x26, x21
    divu    x29, x14, x2
    remu    x30, x14, x2

    li      a0, 0
    li      a7, 93
    ecall
