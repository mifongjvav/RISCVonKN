# Misaligned word load traps with cause 4; the destination register is not written.
.text
.globl _start
_start:
    li      x1, 0x12001
    li      x2, 0x55
    lw      x2, 0(x1)
    li      a0, 0
    li      a7, 93
    ecall
