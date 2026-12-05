# RV64I/M arithmetic with 64-bit constants loaded from memory.
.text
.globl _start
_start:
    la      t0, pool
    ld      x1, 0(t0)       # 0x0123456789abcdef
    ld      x2, 8(t0)       # 0xfedcba9876543210
    add     x3, x1, x2
    sub     x4, x1, x2
    and     x5, x1, x2
    or      x6, x1, x2
    xor     x7, x1, x2
    slli    x8, x1, 12
    srli    x9, x1, 12
    srai    x10, x2, 12
    slt     x11, x2, x1
    sltu    x12, x2, x1
    slti    x13, x2, -1
    sltiu   x14, x1, -1
    addiw   x15, x1, 1
    addw    x16, x1, x2
    subw    x17, x1, x2
    sllw    x18, x1, x2
    srlw    x19, x1, x2
    sraw    x20, x2, x1
    mul     x21, x1, x2
    mulh    x22, x1, x2
    mulhsu  x23, x1, x2
    mulhu   x24, x1, x2
    div     x25, x1, x2
    divu    x26, x1, x2
    rem     x27, x1, x2
    remu    x28, x1, x2
    mulw    x29, x1, x2
    divw    x30, x1, x2
    divuw   x31, x1, x2

    li      a0, 0
    li      a7, 93
    ecall

.data
.align 3
pool:
    .dword  0x0123456789abcdef
    .dword  0xfedcba9876543210
