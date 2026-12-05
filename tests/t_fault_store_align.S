# Misaligned word store traps with cause 6.
.text
.globl _start
_start:
    li      x1, 0x12002
    li      x2, 0x11223344
    sw      x2, 0(x1)
    li      a0, 0
    li      a7, 93
    ecall
