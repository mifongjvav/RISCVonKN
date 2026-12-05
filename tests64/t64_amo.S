# RV64A: LR/SC and AMO.W/D.
.text
.globl _start
_start:
    la      t0, pool
    ld      x1, 0(t0)          # 0x0123456789abcdef
    ld      x2, 8(t0)          # 0xfedcba9876543210
    li      s0, 0x12000

    sd      x1, 0(s0)
    li      x3, 5
    amoadd.d   x1, x3, (s0)
    ld      x2, 0(s0)
    amoswap.d  x4, x3, (s0)
    ld      x5, 0(s0)
    amoxor.d   x6, x3, (s0)
    ld      x7, 0(s0)
    amoor.d    x9, x3, (s0)
    amoand.d   x10, x3, (s0)
    li      x12, -1
    amomax.d   x11, x12, (s0)
    amomin.d   x13, x12, (s0)
    amomaxu.d  x14, x12, (s0)
    amominu.d  x15, x12, (s0)
    ld      x16, 0(s0)

    li      x18, 0x11223344
    sw      x18, 16(s0)
    addi    t2, s0, 16
    li      x19, 0x55
    amoadd.w   x20, x19, (t2)
    lw      x21, 0(t2)
    amoswap.w  x22, x19, (t2)
    amoxor.w   x23, x19, (t2)
    amoor.w    x24, x19, (t2)
    amoand.w   x25, x19, (t2)
    lw      x26, 0(t2)

    lr.d    x27, (s0)
    addi    x28, x27, 1
    sc.d    x29, x28, (s0)
    sc.d    x30, x28, (s0)
    ld      x31, 0(s0)

    lr.w    x1, (t2)
    li      x2, 0x66
    sw      x2, 0(t2)
    sc.w    x3, x2, (t2)
    lw      x4, 0(t2)

    li      a0, 0
    li      a7, 93
    ecall

.data
.align 3
pool:
    .dword  0x0123456789abcdef
    .dword  0xfedcba9876543210
