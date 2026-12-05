package main

// Independent RV32IM reference emulator and test oracle.
// It loads the same ELF32 images as the NekoC interpreter and implements the
// same tiny Linux user-mode syscall subset.  Kept deliberately simple and
// separate from the TypeScript implementation so encoding/semantics bugs are
// unlikely to be duplicated.

import (
	"debug/elf"
	"encoding/hex"
	"encoding/json"
	"flag"
	"fmt"
	"os"
)

const (
	memBytes  = 131072
	stackTop  = memBytes
	heapBase  = 98304
	pageAlign = 4096
)

type machine struct {
	mem      []byte
	regs     [32]uint32
	pc       uint32
	curPC    uint32
	steps    int64
	maxSteps int64
	halted   bool
	faulted  bool
	exitCode int
	errCode  int
	faultPC  uint32
	out      []byte
	heap     uint32
	syscalls int64
	lastSys  uint32
	resv     bool
	resvAddr uint32
	stdin    []byte
	stdinPos int
}

func signExtend(v uint32, bits uint) int32 {
	shift := 32 - bits
	return int32(v<<shift) >> shift
}

func (m *machine) read8(a uint32) (byte, int) {
	if a >= memBytes {
		return 0, 5
	}
	return m.mem[a], 0
}

func (m *machine) read16(a uint32) (uint16, int) {
	if a&1 != 0 {
		return 0, 4
	}
	if a > memBytes-2 {
		return 0, 5
	}
	return uint16(m.mem[a]) | uint16(m.mem[a+1])<<8, 0
}

func (m *machine) read32(a uint32) (uint32, int) {
	if a&3 != 0 {
		return 0, 4
	}
	if a > memBytes-4 {
		return 0, 5
	}
	return uint32(m.mem[a]) | uint32(m.mem[a+1])<<8 | uint32(m.mem[a+2])<<16 | uint32(m.mem[a+3])<<24, 0
}

func (m *machine) write8(a uint32, v byte) int {
	if a >= memBytes {
		return 7
	}
	m.mem[a] = v
	m.resv = false
	return 0
}

func (m *machine) write16(a uint32, v uint16) int {
	if a&1 != 0 {
		return 6
	}
	if a > memBytes-2 {
		return 7
	}
	m.mem[a] = byte(v)
	m.mem[a+1] = byte(v >> 8)
	m.resv = false
	return 0
}

func (m *machine) write32(a uint32, v uint32) int {
	if a&3 != 0 {
		return 6
	}
	if a > memBytes-4 {
		return 7
	}
	m.mem[a] = byte(v)
	m.mem[a+1] = byte(v >> 8)
	m.mem[a+2] = byte(v >> 16)
	m.mem[a+3] = byte(v >> 24)
	m.resv = false
	return 0
}

func (m *machine) fault(code int) {
	if !m.faulted {
		m.faulted = true
		m.errCode = code
		m.faultPC = m.curPC
		m.halted = true
	}
}

func (m *machine) syscall() {
	nr := m.regs[17]
	m.lastSys = nr
	m.syscalls++
	switch nr {
	case 64: // write
		fd, buf, n := int32(m.regs[10]), m.regs[11], m.regs[12]
		if fd != 1 && fd != 2 {
			m.regs[10] = ^uint32(8)
			break
		}
		if n == 0 {
			m.regs[10] = 0
			break
		}
		if buf > memBytes-1 || n > memBytes-buf {
			m.regs[10] = ^uint32(13)
			break
		}
		for i := uint32(0); i < n; i++ {
			m.out = append(m.out, m.mem[buf+i])
		}
		m.regs[10] = n
	case 63: // read
		fd, buf, n := int32(m.regs[10]), m.regs[11], m.regs[12]
		if fd != 0 {
			m.regs[10] = ^uint32(8) // -EBADF
		} else if n == 0 {
			m.regs[10] = 0
		} else if buf > memBytes-1 || n > memBytes-buf {
			m.regs[10] = ^uint32(13) // -EFAULT
		} else {
			cnt := uint32(0)
			for cnt < n && m.stdinPos < len(m.stdin) {
				m.mem[buf+cnt] = m.stdin[m.stdinPos]
				cnt++
				m.stdinPos++
			}
			m.regs[10] = cnt
		}
	case 93, 94: // exit, exit_group
		m.exitCode = int(m.regs[10] & 255)
		m.halted = true
	case 214: // brk
		want := m.regs[10]
		limit := uint32(stackTop - pageAlign)
		if want == 0 {
			m.regs[10] = m.heap
		} else if want >= pageAlign && want <= limit {
			m.heap = want
			m.regs[10] = want
		} else {
			m.regs[10] = m.heap
		}
	case 172, 173:
		m.regs[10] = 1
	case 174, 175, 176, 177:
		m.regs[10] = 0
	case 96:
		m.regs[10] = 1
	case 222: // mmap
		want, length, flags := m.regs[10], m.regs[11], m.regs[13]
		if length == 0 {
			m.regs[10] = ^uint32(21) // -EINVAL
			break
		}
		rounded := (uint64(length) + 4095) &^ 4095
		addr := want
		if flags&16 == 0 || addr == 0 {
			addr = (m.heap + 4095) &^ 4095
		}
		if addr < 4096 || uint64(addr)+rounded > uint64(stackTop-4096) {
			m.regs[10] = ^uint32(11) // -ENOMEM
			break
		}
		m.zeroGuest(addr, uint32(rounded))
		if flags&16 == 0 {
			m.heap = addr + uint32(rounded)
		}
		m.regs[10] = addr
	case 215, 226, 233, 124: // munmap, mprotect, madvise, sched_yield
		m.regs[10] = 0
	case 56: // openat
		m.regs[10] = ^uint32(1) // -ENOENT
	case 57: // close
		m.regs[10] = 0
	case 169: // gettimeofday
		if m.regs[10] != 0 {
			m.zeroGuest(m.regs[10], 8)
		}
		m.regs[10] = 0
	case 113: // clock_gettime
		m.zeroGuest(m.regs[11], 8)
		m.regs[10] = 0
	case 160: // uname
		m.regs[10] = uint32(int32(m.zeroGuest(m.regs[10], 390)))
	case 278: // getrandom
		n := m.regs[11]
		if z := m.zeroGuest(m.regs[10], n); z == 0 {
			m.regs[10] = n
		} else {
			m.regs[10] = uint32(int32(z))
		}
	case 98, 167, 99: // futex (single hart), prctl, set_robust_list
		m.regs[10] = 0
	case 132, 134, 135: // sigaltstack, rt_sigaction, rt_sigprocmask
		m.regs[10] = 0
	case 123: // sched_getaffinity
		size := m.regs[11]
		m.zeroGuest(m.regs[12], size)
		m.regs[10] = size
	case 178:
		m.regs[10] = 1
	default:
		m.regs[10] = ^uint32(37)
	}
}

func cEncI(imm int32, rs1, f3, rd, opcode uint32) uint32 {
	return (uint32(imm)&0xfff)<<20 | (rs1&31)<<15 | (f3&7)<<12 | (rd&31)<<7 | opcode
}

func cEncR(f7, rs2, rs1, f3, rd uint32) uint32 {
	return (f7&0x7f)<<25 | (rs2&31)<<20 | (rs1&31)<<15 | (f3&7)<<12 | (rd&31)<<7 | 0x33
}

func cEncS(imm int32, rs2, rs1, f3 uint32) uint32 {
	u := uint32(imm) & 0xfff
	return ((u>>5)&0x7f)<<25 | (rs2&31)<<20 | (rs1&31)<<15 | (f3&7)<<12 | (u&31)<<7 | 0x23
}

func cEncB(imm int32, rs1, rs2, f3 uint32) uint32 {
	u := uint32(imm) & 0x1fff
	return ((u>>12)&1)<<31 | ((u>>5)&0x3f)<<25 | (rs2&31)<<20 | (rs1&31)<<15 | (f3&7)<<12 | ((u>>1)&0xf)<<8 | ((u>>11)&1)<<7 | 0x63
}

func cEncJ(imm int32, rd uint32) uint32 {
	u := uint32(imm) & 0x1fffff
	return ((u>>20)&1)<<31 | ((u>>1)&0x3ff)<<21 | ((u>>11)&1)<<20 | ((u>>12)&0xff)<<12 | (rd&31)<<7 | 0x6f
}

func cEncU(imm int32, rd uint32) uint32 {
	return ((uint32(imm)>>12)&0xfffff)<<12 | (rd&31)<<7 | 0x37
}

func cSext(v uint32, bits uint) int32 {
	shift := 32 - bits
	return int32(v<<shift) >> shift
}

func expandCompressed(c uint16) (uint32, bool) {
	u := uint32(c)
	op := u & 3
	f3 := (u >> 13) & 7
	rd := (u >> 7) & 31
	rs2 := (u >> 2) & 31
	rdp := ((u >> 2) & 7) + 8
	rs1p := ((u >> 7) & 7) + 8
	rs2p := ((u >> 2) & 7) + 8
	if op == 0 {
		switch f3 {
		case 0: // C.ADDI4SPN
			imm := ((u>>11)&3)<<4 | ((u>>7)&15)<<6 | ((u>>6)&1)<<2 | ((u>>5)&1)<<3
			if imm == 0 {
				return 0, false
			}
			return cEncI(int32(imm), 2, 0, rdp, 0x13), true
		case 2: // C.LW
			off := ((u>>10)&7)<<3 | ((u>>6)&1)<<2 | ((u>>5)&1)<<6
			return cEncI(int32(off), rs1p, 2, rdp, 0x03), true
		case 6: // C.SW
			off := ((u>>10)&7)<<3 | ((u>>6)&1)<<2 | ((u>>5)&1)<<6
			return cEncS(int32(off), rs2p, rs1p, 2), true
		default:
			return 0, false
		}
	}
	if op == 1 {
		switch f3 {
		case 0: // C.NOP / C.ADDI
			imm := ((u>>12)&1)<<5 | ((u >> 2) & 31)
			return cEncI(cSext(imm, 6), rd, 0, rd, 0x13), true
		case 1: // C.JAL
			imm := ((u>>12)&1)<<11 | ((u>>11)&1)<<4 | ((u>>9)&3)<<8 | ((u>>8)&1)<<10 | ((u>>7)&1)<<6 | ((u>>6)&1)<<7 | ((u>>3)&7)<<1 | ((u>>2)&1)<<5
			return cEncJ(cSext(imm, 12), 1), true
		case 2: // C.LI
			imm := ((u>>12)&1)<<5 | ((u >> 2) & 31)
			return cEncI(cSext(imm, 6), 0, 0, rd, 0x13), true
		case 3:
			if rd == 2 { // C.ADDI16SP
				imm := ((u>>12)&1)<<9 | ((u>>6)&1)<<4 | ((u>>5)&1)<<6 | ((u>>3)&3)<<7 | ((u>>2)&1)<<5
				if imm == 0 {
					return 0, false
				}
				return cEncI(cSext(imm, 10), 2, 0, 2, 0x13), true
			}
			if rd != 0 { // C.LUI
				imm := ((u>>12)&1)<<17 | ((u>>2)&31)<<12
				return cEncU(cSext(imm, 18), rd), true
			}
			return 0, false
		case 4:
			f2 := (u >> 10) & 3
			sh := ((u >> 2) & 31) | ((u>>12)&1)<<5
			switch f2 {
			case 0: // C.SRLI
				if u&0x1000 != 0 {
					return 0, false
				}
				return cEncI(int32(sh), rs1p, 5, rs1p, 0x13), true
			case 1: // C.SRAI
				if u&0x1000 != 0 {
					return 0, false
				}
				return cEncI(int32(0x400|sh), rs1p, 5, rs1p, 0x13), true
			case 2: // C.ANDI
				imm := ((u>>12)&1)<<5 | ((u >> 2) & 31)
				return cEncI(cSext(imm, 6), rs1p, 7, rs1p, 0x13), true
			default:
				if u&0x1000 != 0 {
					return 0, false
				}
				switch (u >> 5) & 3 {
				case 0:
					return cEncR(0x20, rs2p, rs1p, 0, rs1p), true
				case 1:
					return cEncR(0, rs2p, rs1p, 4, rs1p), true
				case 2:
					return cEncR(0, rs2p, rs1p, 6, rs1p), true
				default:
					return cEncR(0, rs2p, rs1p, 7, rs1p), true
				}
			}
		case 5: // C.J
			imm := ((u>>12)&1)<<11 | ((u>>11)&1)<<4 | ((u>>9)&3)<<8 | ((u>>8)&1)<<10 | ((u>>7)&1)<<6 | ((u>>6)&1)<<7 | ((u>>3)&7)<<1 | ((u>>2)&1)<<5
			return cEncJ(cSext(imm, 12), 0), true
		default: // C.BEQZ / C.BNEZ
			imm := ((u>>12)&1)<<8 | ((u>>10)&3)<<3 | ((u>>5)&3)<<6 | ((u>>3)&3)<<1 | ((u>>2)&1)<<5
			f3b := uint32(0)
			if f3 == 7 {
				f3b = 1
			}
			return cEncB(cSext(imm, 9), rs1p, 0, f3b), true
		}
	}
	if op == 2 {
		switch f3 {
		case 0: // C.SLLI
			sh := ((u >> 2) & 31) | ((u>>12)&1)<<5
			if u&0x1000 != 0 || rd == 0 {
				return 0, false
			}
			return cEncI(int32(sh), rd, 1, rd, 0x13), true
		case 2: // C.LWSP
			if rd == 0 {
				return 0, false
			}
			off := ((u>>12)&1)<<5 | ((u>>4)&7)<<2 | ((u>>2)&3)<<6
			return cEncI(int32(off), 2, 2, rd, 0x03), true
		case 4:
			if u&0x1000 == 0 {
				if rs2 == 0 { // C.JR
					if rd == 0 {
						return 0, false
					}
					return cEncI(0, rd, 0, 0, 0x67), true
				}
				if rd == 0 { // C.MV
					return 0, false
				}
				return cEncR(0, rs2, 0, 0, rd), true
			}
			if rs2 == 0 {
				if rd == 0 { // C.EBREAK
					return 0x00100073, true
				}
				return cEncI(0, rd, 0, 1, 0x67), true
			}
			if rd == 0 {
				return 0, false
			}
			return cEncR(0, rs2, rd, 0, rd), true
		case 6: // C.SWSP
			off := ((u>>9)&15)<<2 | ((u>>7)&3)<<6
			return cEncS(int32(off), rs2, 2, 2), true
		default:
			return 0, false
		}
	}
	return 0, false
}

func (m *machine) zeroGuest(addr, n uint32) int {
	if n == 0 {
		return 0
	}
	if addr > memBytes-1 || n > memBytes-addr {
		return -14
	}
	for i := uint32(0); i < n; i++ {
		m.mem[addr+i] = 0
	}
	m.resv = false
	return 0
}

func (m *machine) step() {
	m.curPC = m.pc
	half, code := m.read16(m.pc)
	if code != 0 {
		if code == 4 {
			m.fault(0)
		} else {
			m.fault(1)
		}
		return
	}
	var insn uint32
	var ilen uint32
	if half&3 != 3 {
		v, ok := expandCompressed(half)
		if !ok {
			m.fault(2)
			return
		}
		insn = v
		ilen = 2
	} else {
		if m.pc > memBytes-4 {
			m.fault(1)
			return
		}
		w0, _ := m.read32(m.pc &^ 3)
		if m.pc&3 == 0 {
			insn = w0
		} else {
			w1, _ := m.read32((m.pc &^ 3) + 4)
			insn = w0>>16 | w1<<16
		}
		ilen = 4
	}
	pc := m.pc
	m.pc += ilen
	m.steps++
	op := insn & 0x7f
	rd := (insn >> 7) & 31
	f3 := (insn >> 12) & 7
	rs1 := m.regs[(insn>>15)&31]
	rs2 := m.regs[(insn>>20)&31]
	f7 := (insn >> 25) & 0x7f
	set := func(v uint32) {
		if rd != 0 {
			m.regs[rd] = v
		}
	}
	immI := uint32(signExtend(insn>>20, 12))
	immS := uint32(signExtend(((insn>>25)<<5)|((insn>>7)&31), 12))
	immB := uint32(signExtend(((insn>>31)&1)<<12|((insn>>7)&1)<<11|((insn>>25)&0x3f)<<5|((insn>>8)&0xf)<<1, 13))
	immJ := uint32(signExtend(((insn>>31)&1)<<20|((insn>>21)&0x3ff)<<1|((insn>>20)&1)<<11|((insn>>12)&0xff)<<12, 21))
	immU := insn & 0xfffff000
	addr := rs1 + immI

	switch op {
	case 0x37:
		set(immU)
	case 0x17:
		set(pc + immU)
	case 0x6f:
		set(pc + ilen)
		m.pc = pc + immJ
	case 0x67:
		t := (rs1 + immI) &^ 1
		set(pc + ilen)
		m.pc = t
	case 0x63:
		take := false
		switch f3 {
		case 0:
			take = rs1 == rs2
		case 1:
			take = rs1 != rs2
		case 4:
			take = int32(rs1) < int32(rs2)
		case 5:
			take = int32(rs1) >= int32(rs2)
		case 6:
			take = rs1 < rs2
		case 7:
			take = rs1 >= rs2
		default:
			m.fault(2)
			return
		}
		if take {
			m.pc = pc + immB
		}
	case 0x03:
		switch f3 {
		case 0:
			v, c := m.read8(addr)
			if c != 0 {
				m.fault(c)
				return
			}
			set(uint32(int32(int8(v))))
		case 1:
			v, c := m.read16(addr)
			if c != 0 {
				m.fault(c)
				return
			}
			set(uint32(int32(int16(v))))
		case 2:
			v, c := m.read32(addr)
			if c != 0 {
				m.fault(c)
				return
			}
			set(v)
		case 4:
			v, c := m.read8(addr)
			if c != 0 {
				m.fault(c)
				return
			}
			set(uint32(v))
		case 5:
			v, c := m.read16(addr)
			if c != 0 {
				m.fault(c)
				return
			}
			set(uint32(v))
		default:
			m.fault(2)
		}
	case 0x23:
		saddr := rs1 + immS
		switch f3 {
		case 0:
			if c := m.write8(saddr, byte(rs2)); c != 0 {
				m.fault(c)
			}
		case 1:
			if c := m.write16(saddr, uint16(rs2)); c != 0 {
				m.fault(c)
			}
		case 2:
			if c := m.write32(saddr, rs2); c != 0 {
				m.fault(c)
			}
		default:
			m.fault(2)
		}
	case 0x13:
		switch f3 {
		case 0:
			set(rs1 + immI)
		case 2:
			if int32(rs1) < int32(immI) {
				set(1)
			} else {
				set(0)
			}
		case 3:
			if rs1 < immI {
				set(1)
			} else {
				set(0)
			}
		case 4:
			set(rs1 ^ immI)
		case 6:
			set(rs1 | immI)
		case 7:
			set(rs1 & immI)
		case 1:
			set(rs1 << ((insn >> 20) & 31))
		case 5:
			if f7 == 0x20 {
				set(uint32(int32(rs1) >> ((insn >> 20) & 31)))
			} else {
				set(rs1 >> ((insn >> 20) & 31))
			}
		default:
			m.fault(2)
		}
	case 0x33:
		if f7 == 0 {
			switch f3 {
			case 0:
				set(rs1 + rs2)
			case 1:
				set(rs1 << (rs2 & 31))
			case 2:
				if int32(rs1) < int32(rs2) {
					set(1)
				} else {
					set(0)
				}
			case 3:
				if rs1 < rs2 {
					set(1)
				} else {
					set(0)
				}
			case 4:
				set(rs1 ^ rs2)
			case 5:
				set(rs1 >> (rs2 & 31))
			case 6:
				set(rs1 | rs2)
			case 7:
				set(rs1 & rs2)
			default:
				m.fault(2)
			}
		} else if f7 == 0x20 {
			switch f3 {
			case 0:
				set(rs1 - rs2)
			case 5:
				set(uint32(int32(rs1) >> (rs2 & 31)))
			default:
				m.fault(2)
			}
		} else if f7 == 1 {
			sa, sb := int32(rs1), int32(rs2)
			switch f3 {
			case 0:
				set(rs1 * rs2)
			case 1:
				set(uint32(uint64(int64(sa)*int64(sb)) >> 32))
			case 2:
				set(uint32(uint64(int64(sa)*int64(uint64(rs2))) >> 32))
			case 3:
				set(uint32(uint64(uint64(rs1)*uint64(rs2)) >> 32))
			case 4:
				if sb == 0 {
					set(^uint32(0))
				} else if sa == -2147483648 && sb == -1 {
					set(uint32(sa))
				} else {
					set(uint32(sa / sb))
				}
			case 5:
				if rs2 == 0 {
					set(^uint32(0))
				} else {
					set(rs1 / rs2)
				}
			case 6:
				if sb == 0 {
					set(rs1)
				} else if sa == -2147483648 && sb == -1 {
					set(0)
				} else {
					set(uint32(sa % sb))
				}
			case 7:
				if rs2 == 0 {
					set(rs1)
				} else {
					set(rs1 % rs2)
				}
			default:
				m.fault(2)
			}
		} else {
			m.fault(2)
		}
	case 0x2f:
		// RV32A: single-hart implementation, aq/rl ignored.
		if f3 != 2 {
			m.fault(2)
			return
		}
		funct5 := (insn >> 27) & 31
		amoAddr := rs1
		src := rs2
		if funct5 == 2 { // LR.W
			if amoAddr&3 != 0 {
				m.fault(4)
				return
			}
			if amoAddr > memBytes-4 {
				m.fault(5)
				return
			}
			v, _ := m.read32(amoAddr)
			m.resv = true
			m.resvAddr = amoAddr
			set(v)
			return
		}
		if funct5 == 3 { // SC.W
			if amoAddr&3 != 0 {
				m.fault(6)
				return
			}
			if amoAddr > memBytes-4 {
				m.fault(7)
				return
			}
			if m.resv && m.resvAddr == amoAddr {
				m.write32(amoAddr, src)
				set(0)
			} else {
				set(1)
			}
			m.resv = false
			return
		}
		if amoAddr&3 != 0 {
			m.fault(6)
			return
		}
		if amoAddr > memBytes-4 {
			m.fault(7)
			return
		}
		oldv, _ := m.read32(amoAddr)
		nv := oldv
		switch funct5 {
		case 0:
			nv = oldv + src
		case 1:
			nv = src
		case 4:
			nv = oldv ^ src
		case 8:
			nv = oldv | src
		case 12:
			nv = oldv & src
		case 16:
			if int32(oldv) < int32(src) {
				nv = oldv
			} else {
				nv = src
			}
		case 20:
			if int32(oldv) > int32(src) {
				nv = oldv
			} else {
				nv = src
			}
		case 24:
			if oldv < src {
				nv = oldv
			} else {
				nv = src
			}
		case 28:
			if oldv > src {
				nv = oldv
			} else {
				nv = src
			}
		default:
			m.fault(2)
			return
		}
		m.write32(amoAddr, nv)
		set(oldv)
	case 0x0f:
		// fence
	case 0x73:
		if f3 == 0 {
			if insn == 0x73 {
				m.syscall()
			} else if insn == 0x00100073 {
				m.fault(3)
			} else {
				m.fault(2)
			}
		} else {
			// Zicsr, read side only.  cycle/time/instret return the retired
			// instruction count, matching the TypeScript interpreter.
			csr := insn >> 20
			rawRS1 := (insn >> 15) & 31
			if f3 == 1 || f3 == 5 {
				m.fault(2)
				return
			}
			if f3 == 2 || f3 == 3 || f3 == 6 || f3 == 7 {
				if rawRS1 != 0 {
					m.fault(2)
					return
				}
				if csr == 0xc00 || csr == 0xc01 || csr == 0xc02 {
					set(uint32(m.steps))
				} else {
					m.fault(2)
				}
			} else {
				m.fault(2)
			}
		}
	default:
		m.fault(2)
	}
}

func loadELF(path string) (*machine, error) {
	f, err := elf.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	if f.Class != elf.ELFCLASS32 || f.Machine != elf.EM_RISCV {
		return nil, fmt.Errorf("expected ELF32 RISC-V, got %v %v", f.Class, f.Machine)
	}
	m := &machine{mem: make([]byte, memBytes), maxSteps: 500000, heap: heapBase}
	var end uint64
	for _, p := range f.Progs {
		if p.Type != elf.PT_LOAD {
			continue
		}
		buf := make([]byte, p.Filesz)
		if _, err := p.ReadAt(buf, 0); err != nil {
			return nil, err
		}
		if p.Vaddr >= memBytes || p.Filesz > memBytes-p.Vaddr {
			return nil, fmt.Errorf("segment outside memory: %#x+%#x", p.Vaddr, p.Filesz)
		}
		copy(m.mem[p.Vaddr:], buf)
		if p.Vaddr+p.Memsz > end {
			end = p.Vaddr + p.Memsz
		}
		if p.Memsz > p.Filesz {
			// BSS is already zero.
			if p.Vaddr+p.Memsz > memBytes {
				return nil, fmt.Errorf("segment bss outside memory")
			}
		}
	}
	m.heap = uint32((end + 15) &^ 15)
	m.pc = uint32(f.Entry)
	m.regs[2] = stackTop - 16
	return m, nil
}

func main() {
	elfPath := flag.String("elf", "", "ELF32 RISC-V executable")
	inputPath := flag.String("input", "", "optional stdin data file")
	maxSteps := flag.Int64("max-steps", 500000, "instruction budget")
	jsonOut := flag.String("json", "", "optional JSON result path")
	flag.Parse()
	if *elfPath == "" {
		fmt.Fprintln(os.Stderr, "usage: ref -elf prog.elf [-max-steps N] [-json out.json]")
		os.Exit(2)
	}
	m, err := loadELF(*elfPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "ref:", err)
		os.Exit(1)
	}
	if *inputPath != "" {
		b, err := os.ReadFile(*inputPath)
		if err != nil {
			fmt.Fprintln(os.Stderr, "ref:", err)
			os.Exit(1)
		}
		m.stdin = b
	}
	if *maxSteps > 0 {
		m.maxSteps = *maxSteps
	}
	for !m.halted && m.steps < m.maxSteps {
		m.step()
	}
	if !m.halted {
		m.errCode = 99
		m.faultPC = m.curPC
	}
	regs := make([]uint32, 32)
	copy(regs, m.regs[:])
	res := map[string]any{
		"exit":       m.exitCode,
		"error":      m.errCode,
		"faulted":    m.faulted,
		"steps":      m.steps,
		"fault_pc":   m.faultPC,
		"pc":         m.pc,
		"output_hex": hex.EncodeToString(m.out),
		"regs":       regs,
		"syscalls":   m.syscalls,
		"last_sys":   m.lastSys,
	}
	if *jsonOut != "" {
		b, _ := json.MarshalIndent(res, "", "  ")
		if err := os.WriteFile(*jsonOut, b, 0o644); err != nil {
			fmt.Fprintln(os.Stderr, "ref:", err)
			os.Exit(1)
		}
	}
	b, _ := json.Marshal(res)
	fmt.Println(string(b))
}
