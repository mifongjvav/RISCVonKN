# RV64 loads/stores: LD/SD, LWU, lane operations.
.text
.globl _start
_start:
    la      t0, pool
    ld      x1, 0(t0)          # 0x0123456789abcdef
    li      t1, 0x12000
    sd      x1, 0(t1)
    ld      x2, 0(t1)

    lb      x3, 0(t1)
    lbu     x4, 0(t1)
    lh      x5, 0(t1)
    lhu     x6, 0(t1)
    lw      x7, 4(t1)
    lwu     x8, 4(t1)

    li      x9, 0xaa
    sb      x9, 7(t1)
    ld      x10, 0(t1)         # 0xaa23456789abcdef
    li      x11, 0xbbcc
    sh      x11, 6(t1)
    ld      x12, 0(t1)
    li      x13, 0x11223344
    sw      x13, 4(t1)
    ld      x14, 0(t1)

    la      x15, pool
    ld      x16, 8(x15)
    sd      x16, 8(t1)
    ld      x17, 8(t1)
    lw      x18, 12(t1)
    lwu     x19, 12(t1)

    li      a0, 0
    li      a7, 93
    ecall

.data
.align 3
pool:
    .dword  0x0123456789abcdef
    .dword  0xfedcba9876543210
