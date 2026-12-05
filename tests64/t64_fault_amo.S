# Misaligned AMO.D traps with cause 6.
.text
.globl _start
_start:
    li      t0, 0x12004
    li      x1, 5
    amoadd.d x2, x1, (t0)
    li      a0, 0
    li      a7, 93
    ecall
