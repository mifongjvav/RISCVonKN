# Writes to x0 are discarded; reads of x0 are always zero.
.text
.globl _start
_start:
    addi    x0, x0, 1
    li      x1, 5
    add     x0, x1, x1
    lui     x0, 0x12345
    xor     x0, x1, x1
    li      a0, 0
    li      a7, 93
    ecall
