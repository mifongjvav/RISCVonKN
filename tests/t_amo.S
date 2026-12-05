# RV32A AMO.W, LR.W/SC.W and reservation invalidation.
.text
.globl _start
_start:
    li      x1, 0x12000
    li      x2, 0x11223344
    sw      x2, 0(x1)

    li      x3, 5
    amoadd.w   x4, x3, (x1)      # old 0x11223344
    lw      x5, 0(x1)            # 0x11223349
    amoswap.w  x6, x3, (x1)      # old 0x11223349
    lw      x7, 0(x1)            # 5
    amoxor.w   x8, x3, (x1)      # old 5, mem 0
    lw      x9, 0(x1)            # 0
    amoor.w    x10, x3, (x1)     # old 0, mem 5
    amoadd.w.aqrl x11, x3, (x1)  # old 5, mem 10
    amomax.w   x12, x3, (x1)     # old 10, mem 10
    amomin.w   x13, x3, (x1)     # old 10, mem 5
    amomaxu.w  x14, x3, (x1)     # old 5, mem 5
    amominu.w  x15, x3, (x1)     # old 5, mem 5
    li      x16, -1
    amomaxu.w  x17, x16, (x1)    # old 5, mem 0xffffffff
    amomax.w   x18, x16, (x1)    # old -1, mem -1
    lw      x19, 0(x1)

    lr.w    x20, (x1)            # x20 = -1
    addi    x21, x20, 1          # 0
    sc.w    x22, x21, (x1)       # success, mem 0, x22 = 0
    sc.w    x23, x21, (x1)       # no reservation, x23 = 1
    lw      x24, 0(x1)           # 0

    lr.w    x25, (x1)            # 0
    li      x26, 0x55
    sw      x26, 0(x1)           # invalidates reservation
    sc.w    x27, x21, (x1)       # fail, x27 = 1
    lw      x28, 0(x1)           # 0x55

    lr.w    x29, (x1)
    addi    x30, x1, 4
    sc.w    x31, x21, (x30)      # wrong address, x31 = 1

    li      a0, 0
    li      a7, 93
    ecall
