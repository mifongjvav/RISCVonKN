# RV32I loads/stores, little-endian lanes and sign extension.
.text
.globl _start
_start:
    la      x20, data
    lw      x1, 0(x20)          # 0x80ff7f01
    lb      x2, 0(x20)          # 1
    lb      x3, 1(x20)          # 0x7f
    lb      x4, 2(x20)          # -1
    lbu     x5, 2(x20)          # 0xff
    lb      x6, 3(x20)          # -128
    lbu     x7, 3(x20)          # 0x80
    lh      x8, 0(x20)          # 0x7f01
    lhu     x9, 2(x20)          # 0x80ff
    lh      x10, 2(x20)         # 0xffff80ff
    lw      x11, 4(x20)         # 0xdeadbeef

    li      x21, 0x12000
    li      x22, 0x11223344
    sw      x22, 0(x21)
    lw      x23, 0(x21)
    li      x24, 0xaa
    sb      x24, 1(x21)
    lw      x25, 0(x21)         # 0x1122aa44
    li      x26, 0xbbcc
    sh      x26, 2(x21)
    lw      x27, 0(x21)         # 0xbbccaa44
    lbu     x28, 1(x21)         # 0xaa
    lhu     x29, 2(x21)         # 0xbbcc

    li      a0, 0
    li      a7, 93
    ecall

.data
.align 2
data:
    .word   0x80ff7f01
    .word   0xdeadbeef
