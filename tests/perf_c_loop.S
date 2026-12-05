# Compressed loop benchmark.
.text
.globl _start
_start:
    li      s0, 5000
    li      s1, 0
loop:
    c.addi  s1, 1
    c.addi  s0, -1
    c.bnez  s0, loop
    li      a0, 0
    li      a7, 93
    ecall
