# RV32C integer, memory and branch subset.
.text
.globl _start
_start:
    c.li    a0, 5
    c.addi  a0, 3
    c.li    a1, 0
    c.add   a0, a1              # 8
    c.addi  a0, -1              # 7
    c.slli  a0, 2               # 28
    c.srli  a0, 1               # 14
    c.srai  a0, 1               # 7
    c.andi  a0, 15              # 7
    c.li    a2, 6
    c.sub   a0, a2              # 1
    c.xor   a0, a2              # 7
    c.or    a0, a2              # 7
    c.and   a0, a2              # 6
    c.mv    a3, a0              # 6
    c.add   a3, a0              # 12

    c.lui   a4, 0x1000
    c.lui   a4, -4096
    c.addi16sp -16
    c.addi4spn a5, sp, 16
    c.sw    a3, 4(a5)
    c.lw    a3, 4(a5)
    c.swsp  a3, 4(sp)
    c.lwsp  a5, 4(sp)
    c.addi16sp 16

    c.addi16sp -256
    c.swsp  a3, 252(sp)
    c.lwsp  a5, 252(sp)
    c.addi16sp 256

    c.li    s0, 3
cbloop:
    c.addi  s0, -1
    c.bnez  s0, cbloop

    c.li    s0, 0
    c.beqz  s0, beq_t
    c.li    s0, 31
beq_t:
    c.li    s1, 31
    c.bnez  s0, bnez_nt
    c.li    s1, 0
bnez_nt:
    c.li    s2, 0
    c.j     skip_bad
    c.li    s2, 31
skip_bad:
    c.li    s3, 0
    c.jal   sub_c
after_c:
    c.li    s4, 0

    la      a0, after_c
    li      a2, 0
    bne     s5, a0, bad
    li      a2, 1
bad:
    li      a0, 0
    li      a7, 93
    ecall

sub_c:
    c.mv    s5, ra
    c.jr    ra
