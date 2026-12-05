# A compressed instruction is valid at PC+2.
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
    .half   0x0001          # c.nop
    c.li    a0, 0
    li      a7, 93
    c.ebreak                # not reached
