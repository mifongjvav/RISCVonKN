# Jump to a 2-byte-aligned but not 4-byte-aligned target: cause 0.
.text
.globl _start
_start:
    la      x1, target
    addi    x1, x1, 2
    jalr    x0, x1, 0
    li      a0, 0
    li      a7, 93
    ecall
target:
    .half   0x0001          # C.NOP, then a 32-bit instruction at PC+2
    .word   0x00100513      # addi a0, x0, 1
    li      a7, 93
    ecall
