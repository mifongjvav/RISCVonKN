# User-mode access to a machine CSR traps as illegal.
.text
.globl _start
_start:
    li      x1, 7
    csrr    x2, mvendorid
    li      a0, 0
    li      a7, 93
    ecall
