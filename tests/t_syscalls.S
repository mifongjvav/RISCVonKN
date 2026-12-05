# Linux/RISC-V syscall stubs and deterministic time/random data.
.text
.globl _start
_start:
    # mmap(NULL, 4096, RW, MAP_PRIVATE|MAP_ANONYMOUS, -1, 0)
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
    li      a7, 215              # munmap
    ecall
    mv      x2, a0

    mv      a0, x1
    li      a1, 4096
    li      a2, 3
    li      a7, 226              # mprotect
    ecall
    mv      x3, a0

    li      a0, 1
    li      a7, 57               # close
    ecall
    mv      x4, a0

    li      a0, -100
    la      a1, path
    li      a2, 0
    li      a3, 0
    li      a7, 56               # openat
    ecall
    mv      x5, a0

    la      a0, tv
    li      a7, 169              # gettimeofday
    ecall
    mv      x6, a0

    li      a0, 0
    la      a1, tv
    li      a7, 113              # clock_gettime
    ecall
    mv      x7, a0

    la      a0, uts
    li      a7, 160              # uname
    ecall
    mv      x8, a0

    la      a0, rnd
    li      a1, 8
    li      a7, 278              # getrandom
    ecall
    mv      x9, a0

    li      a0, 0
    li      a1, 0
    li      a2, 0
    li      a3, 0
    li      a4, 0
    li      a5, 0
    li      a7, 98               # futex
    ecall
    mv      x10, a0

    li      a0, 1
    li      a1, 2
    li      a2, 3
    li      a3, 4
    li      a4, 5
    li      a7, 167              # prctl
    ecall
    mv      x11, a0

    la      a0, rnd
    li      a1, 8
    li      a2, 3
    li      a7, 233              # madvise
    ecall
    mv      x12, a0

    li      a0, 0
    li      a7, 124              # sched_yield
    ecall
    mv      x13, a0

    li      a0, 0
    li      a1, 8
    la      a2, mask
    li      a7, 123              # sched_getaffinity
    ecall
    mv      x14, a0

    la      a0, tv
    lw      x15, 0(a0)
    lw      x16, 4(a0)
    la      a0, rnd
    lw      x17, 0(a0)

    li      a0, 0
    li      a7, 93
    ecall

.data
.align 2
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
