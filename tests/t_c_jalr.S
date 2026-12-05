# C.JALR / C.JR link address, backward C.J and C.NOP.
.text
.globl _start
_start:
    c.nop
    la      a0, target
    c.jalr  a0              # ra = PC + 2
after:
    c.li    s0, 0
    la      a1, after
    bne     ra, a1, bad_link
    c.li    s0, 1
bad_link:
    c.li    s2, 0
    c.j     fwd
back:
    c.addi  s2, 1
    c.j     done
fwd:
    c.j     back
done:
    li      a0, 0
    li      a7, 93
    ecall

target:
    c.mv    s1, ra
    c.jr    ra
