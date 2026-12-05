//go:build riscv64

#include "textflag.h"

TEXT ·write(SB),NOSPLIT,$0
	MOV	8(X2), A1
	MOV	16(X2), A2
	MOV	$1, A0
	MOV	$64, A7
	ECALL
	RET

TEXT ·_start(SB),NOSPLIT,$0
	CALL	main·main(SB)
	MOV	$0, A0
	MOV	$93, A7
	ECALL

