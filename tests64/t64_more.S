# RV64 W-immediates, additional M cases and LUI sign extension.
.text
.globl _start
_start:
    la      t0, pool
    ld      x1, 0(t0)          # positive 0x0123456789abcdef
    ld      x2, 8(t0)          # negative 0xfedcba9876543210
    ld      x3, 16(t0)         # 0x8000000000000000
    ld      x4, 24(t0)         # 0x7fffffffffffffff

    slliw   x5, x1, 3
    srliw   x6, x2, 3
    sraiw   x7, x2, 3
    remw    x8, x1, x2
    remuw   x9, x1, x2
    divuw   x10, x2, x1
    remuw   x11, x2, x1

    li      x12, 0
    div     x13, x1, x12
    divu    x14, x1, x12
    rem     x15, x1, x12
    remu    x16, x1, x12

    li      x17, -1
    div     x18, x3, x17
    rem     x19, x3, x17
    mulh    x20, x3, x17
    mulhu   x21, x3, x17
    mulhsu  x22, x3, x17

    slli    x23, x1, 63
    srli    x24, x2, 63
    srai    x25, x2, 63

    lui     x26, 0x80000
    lui     x27, 0x7ffff
    auipc   x28, 0
    slti    x29, x2, -1
    sltiu   x30, x1, -1

    li      a0, 0
    li      a7, 93
    ecall

.data
.align 3
pool:
    .dword  0x0123456789abcdef
    .dword  0xfedcba9876543210
    .dword  0x8000000000000000
    .dword  0x7fffffffffffffff
