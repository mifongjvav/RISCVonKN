# Prints "sum=5050" by summing 1..100 and converting with DIVU/REMU.
.text
.globl _start
_start:
    li      s0, 0               # sum
    li      s1, 1               # i
    li      s2, 101
sum_loop:
    add     s0, s0, s1
    addi    s1, s1, 1
    blt     s1, s2, sum_loop

    la      s3, buf
    addi    s3, s3, 7           # fill digits backwards
    li      s5, 10
    li      s6, 1               # digit count
convert:
    remu    s7, s0, s5
    addi    s7, s7, 48          # '0'
    sb      s7, 0(s3)
    addi    s3, s3, -1
    divu    s0, s0, s5
    beq     s0, zero, print
    addi    s6, s6, 1
    j       convert

print:
    la      a1, prefix
    li      a2, 4
    li      a0, 1
    li      a7, 64
    ecall

    addi    a1, s3, 1
    mv      a2, s6
    li      a0, 1
    li      a7, 64
    ecall

    la      a1, newline
    li      a2, 1
    li      a0, 1
    li      a7, 64
    ecall

    li      a0, 0
    li      a7, 93
    ecall

.data
prefix:
    .ascii  "sum="
newline:
    .byte   10
buf:
    .space  8
