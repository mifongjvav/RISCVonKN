# RV64 loop benchmark.
.text
.globl _start
_start:
    li      s0, 5000
    li      s1, 0
loop:
    addi    s1, s1, 1
    addi    s0, s0, -1
    bne     s0, x0, loop
    li      a0, 0
    li      a7, 93
    ecall
