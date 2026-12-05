# Zicsr read side: cycle/time/instret are readable; writing them traps.
.text
.globl _start
_start:
    rdcycle   x1
    rdtime    x2
    rdinstret x3
    csrr      x4, cycle
    csrr      x5, time
    csrrw     x6, cycle, x0
    li        a0, 0
    li        a7, 93
    ecall
