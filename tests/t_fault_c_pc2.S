# A 32-bit instruction at PC+2 is an instruction-address-misaligned trap.
.text
.globl _start
_start:
    la      t0, target
    addi    t0, t0, 2
    jalr    x0, t0, 0
    li      a0, 0
    li      a7, 93
    ecall
.align 2
target:
    addi    a0, x0, 1
    li      a7, 93
    ecall
