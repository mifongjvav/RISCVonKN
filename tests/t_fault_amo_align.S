# Misaligned AMO traps with store/AMO address misaligned (cause 6).
.text
.globl _start
_start:
    li      x1, 0x12002
    li      x2, 1
    amoadd.w x3, x2, (x1)
    li      a0, 0
    li      a7, 93
    ecall
