# EBREAK traps with cause 3.
.text
.globl _start
_start:
    li      x1, 1
    ebreak
    li      a0, 0
    li      a7, 93
    ecall
