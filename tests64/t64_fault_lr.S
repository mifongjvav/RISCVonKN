# Misaligned LR.D traps with cause 4.
.text
.globl _start
_start:
    li      t0, 0x12004
    lr.d    x1, (t0)
    li      a0, 0
    li      a7, 93
    ecall
