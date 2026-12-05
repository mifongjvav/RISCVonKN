# RV64 branches, JAL/JALR and backward loops.
.text
.globl _start
_start:
    la      t0, pool
    ld      x1, 0(t0)          # positive
    ld      x2, 8(t0)          # negative
    li      x3, 0
    li      x4, 1

    li      x10, 0
    beq     x1, x1, beq_t
    li      x10, 0xbad
beq_t:
    li      x11, 0xbad
    bne     x1, x2, bne_t
    li      x11, 0
bne_t:
    li      x12, 0
    blt     x2, x1, blt_t
    li      x12, 0xbad
blt_t:
    li      x13, 0xbad
    bltu    x2, x1, bltu_nt
    li      x13, 0
bltu_nt:
    li      x14, 0
    bge     x1, x2, bge_t
    li      x14, 0xbad
bge_t:
    li      x15, 0xbad
    bgeu    x1, x2, bgeu_nt
    li      x15, 0
bgeu_nt:

    li      x16, 0
    jal     x17, jal_target
    li      x16, 0xbad
jal_target:
    la      x18, after_jal
    li      x19, 0
    la      x20, sub_target
    jalr    ra, x20, 0
    li      x19, 0xbad
after_jal:
    li      x22, 0

    li      x23, 0
    li      x24, 4
loop:
    addi    x23, x23, 1
    addi    x24, x24, -1
    bne     x24, x3, loop

    li      a0, 0
    li      a7, 93
    ecall

sub_target:
    li      x22, 77
    ret

.data
.align 3
pool:
    .dword  0x0123456789abcdef
    .dword  0xfedcba9876543210
