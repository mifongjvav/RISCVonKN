# Loop benchmark / branch + integer ALU stress.
.text
.globl _start
_start:
    li      x1, 0
    li      x2, 5000
loop:
    addi    x1, x1, 1
    addi    x2, x2, -1
    bne     x2, x0, loop
    li      a0, 0
    li      a7, 93
    ecall
