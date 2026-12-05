# Isolate 64x64 high multiply operands from the failing fuzz seed.
.text
.globl _start
_start:
    la      t0, pool
    ld      x20, 0(t0)
    ld      x16, 8(t0)
    mulh    x23, x20, x16
    mulhsu  x24, x20, x16
    mul     x25, x20, x16
    mulhu   x22, x20, x16
    li      a0, 0
    li      a7, 93
    ecall
.data
.align 3
pool:
    .dword  0xfd13bfc75ffffb27
    .dword  0xf54fc6f0b89a171f
