# read(0) from injected stdin, then echo it; second read is EOF.
.text
.globl _start
_start:
    la      a1, buf
    li      a2, 16
    li      a0, 0
    li      a7, 63
    ecall
    mv      s0, a0

    la      a1, buf
    mv      a2, s0
    li      a0, 1
    li      a7, 64
    ecall

    li      a0, 0
    la      a1, buf
    li      a2, 4
    li      a7, 63
    ecall
    mv      s1, a0

    li      a0, 9
    la      a1, buf
    li      a2, 1
    li      a7, 63
    ecall
    mv      s2, a0

    li      a0, 0
    li      a7, 93
    ecall

.data
buf:
    .space 32
