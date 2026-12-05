# Last valid bytes/words at the top of guest memory.
.text
.globl _start
_start:
    li      x1, 0x1fffc
    li      x2, 0x11223344
    sw      x2, 0(x1)
    lw      x3, 0(x1)
    addi    x4, x1, 3
    li      x5, 0xaa
    sb      x5, 0(x4)
    lbu     x6, 0(x4)
    lhu     x7, 2(x1)
    lh      x8, 2(x1)
    addi    x9, x1, 2
    lhu     x10, 0(x9)
    lw      x11, 0(x1)
    li      a0, 0
    li      a7, 93
    ecall
