# RV64C integer, LD/SD, stack loads and control flow.
.text
.globl _start
_start:
    c.li    a0, 5
    c.addi  a0, 3
    c.addiw a0, 1
    c.slli  a0, 40
    c.srli  a0, 40
    c.srai  a0, 40
    c.andi  a0, 31

    li      s0, 0x12000
    li      s1, 0x11223344
    c.sw    s1, 0(s0)
    c.lw    a1, 0(s0)
    c.sd    s1, 8(s0)
    c.ld    a2, 8(s0)

    c.addi16sp -496
    c.sdsp  a2, 504(sp)
    c.ldsp  a3, 504(sp)
    c.addi16sp 496

    li      a4, 0x1234
    li      a5, 0x5678
    c.mv    a4, a5
    c.add   a4, a5
    c.sub   a4, a5
    c.xor   a4, a5
    c.or    a4, a5
    c.and   a4, a5
    c.subw  a4, a5
    c.addw  a4, a5

    c.li    s1, 0
    c.beqz  s1, beq_ok
    c.li    s1, 1
beq_ok:
    c.li    s1, 1
    c.bnez  s1, bnez_ok
    c.li    s1, 2
bnez_ok:
    c.li    s3, 0
    c.j     skip_bad
    c.li    s3, 3
skip_bad:

    la      a0, sub_c
    c.jalr  a0
after_c:
    c.li    s4, 0

    c.li    s1, 3
cloop:
    c.addi  s1, -1
    c.bnez  s1, cloop

    li      a0, 0
    li      a7, 93
    ecall

sub_c:
    c.mv    s6, ra
    c.jr    ra
