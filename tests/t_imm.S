# RV32I OP-IMM, LUI and AUIPC.
.text
.globl _start
_start:
    li      x1, 100
    addi    x2, x1, -50         # 50
    addi    x3, x1, 2000        # 2100
    slti    x4, x1, 101         # 1
    slti    x5, x1, 100         # 0
    sltiu   x6, x1, -1          # 1
    sltiu   x7, x1, 100         # 0
    xori    x8, x1, 15          # 107
    ori     x9, x1, 256         # 356
    andi    x10, x1, 60         # 36
    lui     x11, 0x12345        # 0x12345000
    auipc   x12, 0              # address of this auipc
    li      x13, -1
    slli    x14, x13, 1         # 0xfffffffe
    srli    x15, x13, 1         # 0x7fffffff
    srai    x16, x13, 1         # 0xffffffff
    li      x17, -2048
    addi    x18, x0, -2048      # -2048
    li      x19, 2047
    addi    x20, x0, 2047       # 2047
    li      x21, 0x80000000
    srli    x22, x21, 31        # 1
    srai    x23, x21, 31        # 0xffffffff
    li      a0, 0
    li      a7, 93
    ecall
