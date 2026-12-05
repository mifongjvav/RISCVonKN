# Misaligned LR.W traps with load address misaligned (cause 4).
.text
.globl _start
_start:
    li      x1, 0x12001
    lr.w    x2, (x1)
    li      a0, 0
    li      a7, 93
    ecall
