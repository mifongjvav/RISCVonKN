# Backward JAL and JALR bit-0 clearing.
.text
.globl _start
_start:
    li      x1, 0
    jal     x2, skip
back:
    addi    x1, x1, 1
    jal     x0, done
skip:
    jal     x3, back
done:
    la      x4, target
    addi    x4, x4, 1       # bit 0 set; jalr must clear it
    jalr    x5, x4, 0
    li      x6, 0xbad
target:
    mv      x6, x5
    li      a0, 0
    li      a7, 93
    ecall
