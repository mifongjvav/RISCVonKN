# RV32I OP (register-register) including shifts and signed/unsigned compares.
.text
.globl _start
_start:
    li      x1, 0x7fffffff
    li      x2, 1
    add     x3, x1, x2          # 0x80000000
    sub     x4, x2, x1          # 0x80000002
    li      x5, 0x12345678
    li      x6, 4
    sll     x7, x5, x6          # 0x23456780
    li      x8, -1
    srl     x9, x8, x6          # 0x0fffffff
    sra     x10, x8, x6         # 0xffffffff
    slt     x11, x8, x5         # 1
    sltu    x12, x8, x5         # 0
    xor     x13, x5, x8         # 0xedcba987
    or      x14, x5, x8         # 0xffffffff
    and     x15, x5, x8         # 0x12345678
    slt     x16, x5, x8         # 0
    sltu    x17, x5, x8         # 1
    li      x18, 31
    sll     x19, x2, x18        # 0x80000000
    srl     x20, x8, x18        # 1
    sra     x21, x8, x18        # 0xffffffff
    li      x22, 33
    sll     x23, x2, x22        # shift count masked to 1 => 2
    li      a0, 0
    li      a7, 93
    ecall
