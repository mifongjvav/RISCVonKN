# Linux/RISC-V ecall ABI subset: write/read/brk/getpid/ENOSYS/exit.
.text
.globl _start
_start:
    la      a1, ok
    li      a0, 1
    li      a2, 3
    li      a7, 64
    ecall
    mv      x1, a0              # 3

    li      a0, 99
    la      a1, ok
    li      a2, 1
    li      a7, 64
    ecall
    mv      x2, a0              # -EBADF

    li      a0, 1
    la      a1, ok
    li      a2, 0
    li      a7, 64
    ecall
    mv      x3, a0              # 0

    li      a0, 0
    la      a1, ok
    li      a2, 1
    li      a7, 63
    ecall
    mv      x4, a0              # EOF

    li      a0, 0
    li      a7, 214
    ecall
    mv      x5, a0              # initial brk

    li      a0, 0x14000
    li      a7, 214
    ecall
    mv      x6, a0              # new brk

    li      a0, 0
    li      a7, 214
    ecall
    mv      x7, a0              # 0x14000

    li      a7, 172
    ecall
    mv      x8, a0              # getpid

    li      a0, 0
    li      a7, 999
    ecall
    mv      x9, a0              # -ENOSYS

    li      a0, 42
    li      a7, 93
    ecall

.data
ok:
    .asciz "OK\n"
