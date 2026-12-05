# RV32I JAL / JALR / call / ret and rd==rs1 behavior.
.text
.globl _start
_start:
    # Forward JAL: x1 receives the address of the skipped bad instruction.
    li      x10, 0
    jal     x1, label1
bad1:
    li      x10, 0xbad
label1:
    la      x11, bad1
    li      x12, 0

    # JAL with rd=x0 must not write a link register.
    jal     x0, label2
    li      x12, 0xbad
label2:

    # JAL + ret: x1 survives the return.
    li      x13, 0
    jal     x1, sub1
    mv      x13, x1
    li      x14, 0
    call    sub2
    mv      x14, ra

    # JALR rd == rs1: old rs1 is used, then rd is overwritten with the link.
    la      x5, jalr_target
    jalr    x5, x5, 0
    li      x15, 0xbad
jalr_target:
    mv      x15, x5

    # JALR with an explicit offset.
    la      x6, jalr_target2
    addi    x6, x6, 4
    jalr    x7, x6, -4
    li      x16, 0xbad
jalr_target2:
    mv      x16, x7

    li      a0, 0
    li      a7, 93
    ecall

sub1:
    addi    x21, x21, 1
    ret

sub2:
    addi    x22, x22, 1
    ret
