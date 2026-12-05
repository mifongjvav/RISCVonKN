# C.EBREAK traps with cause 3.
.text
.globl _start
_start:
    c.ebreak
    li      a0, 0
    li      a7, 93
    ecall
