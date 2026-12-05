# Illegal all-zero instruction traps with cause 2.
.text
.globl _start
_start:
    li      x1, 1
    .word   0x00000000
    li      a0, 0
    li      a7, 93
    ecall
