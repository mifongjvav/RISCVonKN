# RV32I conditional branches, taken and not-taken cases.
.text
.globl _start
_start:
    li      x1, 0
    li      x2, 1
    li      x3, -1

    li      x10, 0
    beq     x1, x1, beq_t
    li      x10, 0xbad
beq_t:

    li      x11, 0xbad
    beq     x1, x2, beq_nt
    li      x11, 0
beq_nt:

    li      x12, 0
    bne     x1, x2, bne_t
    li      x12, 0xbad
bne_t:

    li      x13, 0xbad
    bne     x1, x1, bne_nt
    li      x13, 0
bne_nt:

    li      x14, 0
    blt     x3, x1, blt_t
    li      x14, 0xbad
blt_t:

    li      x15, 0xbad
    blt     x1, x3, blt_nt
    li      x15, 0
blt_nt:

    li      x16, 0
    bge     x1, x3, bge_t
    li      x16, 0xbad
bge_t:

    li      x17, 0xbad
    bge     x3, x1, bge_nt
    li      x17, 0
bge_nt:

    li      x18, 0
    bltu    x1, x3, bltu_t
    li      x18, 0xbad
bltu_t:

    li      x19, 0xbad
    bltu    x3, x1, bltu_nt
    li      x19, 0
bltu_nt:

    li      x20, 0
    bgeu    x3, x1, bgeu_t
    li      x20, 0xbad
bgeu_t:

    li      x21, 0xbad
    bgeu    x1, x3, bgeu_nt
    li      x21, 0
bgeu_nt:

    li      a0, 0
    li      a7, 93
    ecall
