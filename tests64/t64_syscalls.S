# RV64 syscall stubs: mmap/time/uname/random/no-ops.
.text
.globl _start
_start:
    li      a0, 0
    li      a1, 4096
    li      a2, 3
    li      a3, 0x22
    li      a4, -1
    li      a5, 0
    li      a7, 222
    ecall
    mv      x1, a0

    mv      a0, x1
    li      a1, 4096
    li      a7, 215
    ecall
    mv      x2, a0

    mv      a0, x1
    li      a1, 4096
    li      a2, 3
    li      a7, 226
    ecall
    mv      x3, a0

    li      a0, 1
    li      a7, 57
    ecall
    mv      x4, a0

    li      a0, -100
    la      a1, path
    li      a2, 0
    li      a3, 0
    li      a7, 56
    ecall
    mv      x5, a0

    la      a0, tv
    li      a7, 169
    ecall
    mv      x6, a0

    li      a0, 0
    la      a1, tv
    li      a7, 113
    ecall
    mv      x7, a0

    la      a0, uts
    li      a7, 160
    ecall
    mv      x8, a0

    la      a0, rnd
    li      a1, 8
    li      a7, 278
    ecall
    mv      x9, a0

    li      a0, 0
    li      a7, 98
    ecall
    mv      x10, a0

    li      a0, 1
    li      a7, 167
    ecall
    mv      x11, a0

    li      a0, 0
    li      a7, 124
    ecall
    mv      x12, a0

    li      a0, 0
    li      a1, 8
    la      a2, mask
    li      a7, 123
    ecall
    mv      x13, a0

    la      a0, tv
    lw      x14, 0(a0)
    lw      x15, 4(a0)
    la      a0, rnd
    lw      x16, 0(a0)

    li      a0, 0
    li      a7, 93
    ecall

.data
.align 3
tv:
    .space 16
mask:
    .space 8
uts:
    .space 400
rnd:
    .space 16
path:
    .asciz "/dev/null"
