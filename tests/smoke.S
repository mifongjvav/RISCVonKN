# Basic RP32 user-mode smoke test: write "PASS\n" and exit(0).
.text
.globl _start
_start:
    li      a0, 1
    la      a1, msg
    li      a2, 5
    li      a7, 64          # write
    ecall

    li      a0, 0
    li      a7, 93          # exit
    ecall

.data
msg:
    .asciz "PASS\n"
