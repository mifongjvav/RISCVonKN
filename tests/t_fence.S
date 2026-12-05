# FENCE and FENCE.I are no-ops on the uniprocessor model.
.text
.globl _start
_start:
    li      x1, 7
    fence
    addi    x2, x1, 1
    fence.i
    addi    x3, x2, 1
    li      a0, 0
    li      a7, 93
    ecall
