# Load beyond the 128 KiB guest memory traps with cause 5.
.text
.globl _start
_start:
    li      x1, 0x1fffc
    lw      x2, 0(x1)
    addi    x1, x1, 4
    lw      x3, 0(x1)
    li      a0, 0
    li      a7, 93
    ecall
