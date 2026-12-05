// RV32IM user-mode interpreter, written in the NekoC TypeScript subset.
//
// Design notes:
// - The guest sees a 128 KiB byte-addressed memory. It is stored in the
//   project list "mem" as 32768 little-endian 32-bit words. Test cases are
//   injected into this list by tools/mkcase.py; no runtime ELF parser.
// - The 32 RISC-V registers live in the project list "regs".
// - "config" is [entry, maxSteps, stackTop, heapBase]; the runner fills it.
// - Implemented: RV32I + M, ecall ABI compatible with Linux/RISC-V for
//   write/read/exit/brk/getpid. Everything runs inside a warp block, so the
//   engine executes up to its per-frame budget before yielding.
//
// This file is intentionally a single NekoC entry module: imported modules
// only support exported functions, while the CPU needs shared mutable state.

const MEM_BYTES = 131072;
const MEM_WORDS = 32768;
const DEFAULT_ENTRY = 65536;
const DEFAULT_MAX_STEPS = 200000;
const DEFAULT_STACK_TOP = 131072;
const DEFAULT_HEAP_BASE = 98304;

let pc = 0;
let curPc = 0;
let insn = 0;
let halted = 0;
let exitCode = 0;
let errorCode = 0;
let faulted = 0;
let faultPc = 0;
let steps = 0;
let maxSteps = DEFAULT_MAX_STEPS;
let stackTop = DEFAULT_STACK_TOP;
let heapPtr = 0;
let outText = "";
let syscallCount = 0;
let lastSyscall = 0;
let resvValid = 0;
let resvAddr = 0;
let stdinPos = 0;
let instrLen = 4;

// ---------------------------------------------------------------------------
// Setup
// ---------------------------------------------------------------------------

function ensureLists(): void {
  let i = 0;
  if (listLength("mem") < MEM_WORDS) {
    i = listLength("mem");
    while (i < MEM_WORDS) {
      appendList("mem", 0);
      i = i + 1;
    }
  }
  if (listLength("regs") < 32) {
    i = listLength("regs");
    while (i < 32) {
      appendList("regs", 0);
      i = i + 1;
    }
  }
  if (listLength("config") < 4) {
    i = listLength("config");
    while (i < 4) {
      if (i === 0) {
        appendList("config", DEFAULT_ENTRY);
      } else if (i === 1) {
        appendList("config", DEFAULT_MAX_STEPS);
      } else if (i === 2) {
        appendList("config", DEFAULT_STACK_TOP);
      } else {
        appendList("config", DEFAULT_HEAP_BASE);
      }
      i = i + 1;
    }
  }
}

function resetState(): void {
  pc = 0;
  curPc = 0;
  insn = 0;
  halted = 0;
  exitCode = 0;
  errorCode = 0;
  faulted = 0;
  faultPc = 0;
  steps = 0;
  maxSteps = DEFAULT_MAX_STEPS;
  stackTop = DEFAULT_STACK_TOP;
  heapPtr = DEFAULT_HEAP_BASE;
  outText = "";
  syscallCount = 0;
  lastSyscall = 0;
  resvValid = 0;
  resvAddr = 0;
  stdinPos = 0;
  instrLen = 4;

  let i = 0;
  while (i < 32) {
    replaceListItem("regs", "any", i + 1, 0);
    i = i + 1;
  }

  const cfgLen = listLength("config");
  if (cfgLen >= 1) {
    pc = listItem<number>("config", "any", 1) >>> 0;
  } else {
    pc = DEFAULT_ENTRY;
  }
  if (cfgLen >= 2) {
    maxSteps = listItem<number>("config", "any", 2) | 0;
  }
  if (maxSteps <= 0) {
    maxSteps = DEFAULT_MAX_STEPS;
  }
  if (cfgLen >= 3) {
    stackTop = listItem<number>("config", "any", 3) >>> 0;
  }
  if (cfgLen >= 4) {
    heapPtr = listItem<number>("config", "any", 4) >>> 0;
  }
  if (stackTop <= 0 || stackTop > MEM_BYTES) {
    stackTop = DEFAULT_STACK_TOP;
  }
  // x2 = stack pointer, 16-byte aligned. x0 is hard-wired below.
  writeReg(2, (stackTop - 16) >>> 0);
}

// ---------------------------------------------------------------------------
// Register file
// ---------------------------------------------------------------------------

function readReg(n: number): number {
  if (n === 0) {
    return 0;
  }
  const v = listItem<number>("regs", "any", (n & 31) + 1);
  return v | 0;
}

function writeReg(n: number, v: number): void {
  if (n !== 0) {
    replaceListItem("regs", "any", (n & 31) + 1, v | 0);
  }
}

// ---------------------------------------------------------------------------
// Fault and memory
// ---------------------------------------------------------------------------

function setFault(cause: number): void {
  if (faulted === 0) {
    faulted = 1;
    errorCode = cause;
    faultPc = curPc >>> 0;
    halted = 1;
  }
}

function fetchWord(address: number): number {
  const u = address >>> 0;
  let v = 0;
  if ((u & 3) !== 0) {
    setFault(0);
  } else if (u > MEM_BYTES - 4) {
    setFault(1);
  } else {
    const item = listItem<number>("mem", "any", (u >>> 2) + 1);
    v = item | 0;
  }
  return v;
}

function fetchHalf(address: number): number {
  const u = address >>> 0;
  let v = 0;
  if ((u & 1) !== 0) {
    setFault(0);
  } else if (u > MEM_BYTES - 2) {
    setFault(1);
  } else {
    const w = listItem<number>("mem", "any", (u >>> 2) + 1) | 0;
    v = (w >>> ((u & 3) * 8)) & 65535;
  }
  return v;
}

function loadByte(address: number): number {
  const u = address >>> 0;
  let v = 0;
  if (u > MEM_BYTES - 1) {
    setFault(5);
  } else {
    const w = listItem<number>("mem", "any", (u >>> 2) + 1) | 0;
    v = (w >>> ((u & 3) * 8)) & 255;
  }
  return v;
}

function loadHalf(address: number): number {
  const u = address >>> 0;
  let v = 0;
  if ((u & 1) !== 0) {
    setFault(4);
  } else if (u > MEM_BYTES - 2) {
    setFault(5);
  } else {
    const w = listItem<number>("mem", "any", (u >>> 2) + 1) | 0;
    v = (w >>> ((u & 3) * 8)) & 65535;
  }
  return v;
}

function loadWord(address: number): number {
  const u = address >>> 0;
  let v = 0;
  if ((u & 3) !== 0) {
    setFault(4);
  } else if (u > MEM_BYTES - 4) {
    setFault(5);
  } else {
    const item = listItem<number>("mem", "any", (u >>> 2) + 1);
    v = item | 0;
  }
  return v;
}

function storeByte(address: number, value: number): void {
  resvValid = 0;
  const u = address >>> 0;
  if (u > MEM_BYTES - 1) {
    setFault(7);
  } else {
    const idx = (u >>> 2) + 1;
    const old = listItem<number>("mem", "any", idx) | 0;
    const shift = (u & 3) * 8;
    const oldByte = (old >>> shift) & 255;
    const w = old - (oldByte << shift) + ((value & 255) << shift);
    replaceListItem("mem", "any", idx, w | 0);
  }
}

function storeHalf(address: number, value: number): void {
  resvValid = 0;
  const u = address >>> 0;
  if ((u & 1) !== 0) {
    setFault(6);
  } else if (u > MEM_BYTES - 2) {
    setFault(7);
  } else {
    const idx = (u >>> 2) + 1;
    const old = listItem<number>("mem", "any", idx) | 0;
    const shift = (u & 3) * 8;
    const oldHalf = (old >>> shift) & 65535;
    const w = old - (oldHalf << shift) + ((value & 65535) << shift);
    replaceListItem("mem", "any", idx, w | 0);
  }
}

function storeWord(address: number, value: number): void {
  resvValid = 0;
  const u = address >>> 0;
  if ((u & 3) !== 0) {
    setFault(6);
  } else if (u > MEM_BYTES - 4) {
    setFault(7);
  } else {
    replaceListItem("mem", "any", (u >>> 2) + 1, value | 0);
  }
}

// ---------------------------------------------------------------------------
// 32-bit helpers
// ---------------------------------------------------------------------------

function abs32(x: number): number {
  let r = 0;
  if (x < 0) {
    r = (-x) >>> 0;
  } else {
    r = x >>> 0;
  }
  return r;
}

function mulLow(a: number, b: number): number {
  const a0 = a & 65535;
  const a1 = (a >>> 16) & 65535;
  const b0 = b & 65535;
  const b1 = (b >>> 16) & 65535;
  const p0 = a0 * b0;
  const p1 = a0 * b1 + a1 * b0;
  const mid = (p0 >>> 16) + (p1 & 65535);
  return ((p0 & 65535) + ((mid & 65535) << 16)) | 0;
}

function mulHighU(a: number, b: number): number {
  const a0 = a & 65535;
  const a1 = (a >>> 16) & 65535;
  const b0 = b & 65535;
  const b1 = (b >>> 16) & 65535;
  const p0 = a0 * b0;
  const p1 = a0 * b1 + a1 * b0;
  const p2 = a1 * b1;
  // p1 can be 33 bits, so split it with arithmetic instead of > 32-bit
  // JavaScript bitwise operators, which would drop the top bit.
  const c1 = Math.floor(p1 / 65536);
  const r1 = p1 - c1 * 65536;
  const mid = (p0 >>> 16) + r1;
  const carry = Math.floor(mid / 65536);
  return (p2 + c1 + carry) | 0;
}

function negHigh(hi: number, lo: number): number {
  let r = 0;
  if (lo === 0) {
    r = -hi;
  } else {
    r = -hi - 1;
  }
  return r | 0;
}

function mulHighS(a: number, b: number): number {
  const x = a | 0;
  const y = b | 0;
  const ah = abs32(x);
  const bh = abs32(y);
  const hi = mulHighU(ah, bh);
  const lo = mulLow(ah, bh);
  if ((x < 0) !== (y < 0)) {
    return negHigh(hi, lo);
  }
  return hi;
}

function mulHighSU(a: number, b: number): number {
  const x = a | 0;
  const ah = abs32(x);
  const bh = b >>> 0;
  const hi = mulHighU(ah, bh);
  const lo = mulLow(ah, bh);
  if (x < 0) {
    return negHigh(hi, lo);
  }
  return hi;
}

function divS(a: number, b: number): number {
  const x = a | 0;
  const y = b | 0;
  let q = 0;
  if (y === 0) {
    q = -1;
  } else if (x === -2147483648 && y === -1) {
    q = x;
  } else {
    q = Math.trunc(x / y) | 0;
  }
  return q;
}

function divU(a: number, b: number): number {
  const y = b >>> 0;
  let q = 0;
  if (y === 0) {
    q = -1;
  } else {
    q = Math.floor((a >>> 0) / y) >>> 0;
  }
  return q;
}

function remS(a: number, b: number): number {
  const x = a | 0;
  const y = b | 0;
  let r = 0;
  if (y === 0) {
    r = x;
  } else if (x === -2147483648 && y === -1) {
    r = 0;
  } else {
    r = (x % y) | 0;
  }
  return r;
}

function remU(a: number, b: number): number {
  const x = a >>> 0;
  const y = b >>> 0;
  let r = 0;
  if (y === 0) {
    r = x;
  } else {
    r = (x % y) >>> 0;
  }
  return r;
}

// ---------------------------------------------------------------------------
// Syscalls (Linux/RISC-V user ABI)
// ---------------------------------------------------------------------------

const ASCII = " !\"#$%&'()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_`abcdefghijklmnopqrstuvwxyz{|}~";

function appendOutputByte(ch: number): void {
  appendList("outBytes", ch & 255);
  if (ch === 10) {
    outText = outText + "\n";
  } else if (ch === 9) {
    outText = outText + "\t";
  } else if (ch >= 32 && ch <= 126) {
    outText = outText + ASCII.charAt(ch - 32);
  } else if (ch === 13) {
    outText = outText + "\n";
  } else {
    outText = outText + ".";
  }
}

function writeGuest(fd: number, buf: number, len: number): number {
  let ret = -9;
  if (fd === 1 || fd === 2) {
    const u = buf >>> 0;
    const n = len >>> 0;
    if (n === 0) {
      ret = 0;
    } else if (u > MEM_BYTES - 1 || n > MEM_BYTES - u) {
      ret = -14;
    } else {
      let i = 0;
      while (i < n) {
        const ch = loadByte((u + i) >>> 0);
        appendOutputByte(ch);
        i = i + 1;
      }
      ret = n | 0;
    }
  } else if (fd === 0) {
    ret = -9;
  }
  return ret;
}

function zeroGuest(addr: number, len: number): number {
  const u = addr >>> 0;
  const n = len >>> 0;
  let ret = 0;
  if (n !== 0) {
    if (u > MEM_BYTES - 1 || n > MEM_BYTES - u) {
      ret = -14;
    } else {
      let i = 0;
      while (i < n) {
        storeByte((u + i) >>> 0, 0);
        i = i + 1;
      }
    }
  }
  return ret;
}

function readGuest(fd: number, buf: number, len: number): number {
  let ret = -9;
  if (fd === 0) {
    const u = buf >>> 0;
    const n = len >>> 0;
    if (n === 0) {
      ret = 0;
    } else if (u > MEM_BYTES - 1 || n > MEM_BYTES - u) {
      ret = -14;
    } else {
      const avail = listLength("stdin");
      let count = 0;
      while (stdinPos < avail && count < n) {
        const ch = listItem<number>("stdin", "any", stdinPos + 1) | 0;
        storeByte((u + count) >>> 0, ch & 255);
        stdinPos = stdinPos + 1;
        count = count + 1;
      }
      ret = count;
    }
  }
  return ret;
}

function doSyscall(): void {
  const nr = readReg(17) >>> 0;
  lastSyscall = nr;
  syscallCount = syscallCount + 1;
  if (nr === 64) {
    const ret = writeGuest(readReg(10) | 0, readReg(11) >>> 0, readReg(12) >>> 0);
    writeReg(10, ret);
  } else if (nr === 63) {
    writeReg(10, readGuest(readReg(10) | 0, readReg(11) >>> 0, readReg(12) >>> 0));
  } else if (nr === 93 || nr === 94) {
    exitCode = readReg(10) & 255;
    halted = 1;
  } else if (nr === 214) {
    const want = readReg(10) >>> 0;
    const limit = (stackTop - 4096) >>> 0;
    if (want === 0) {
      writeReg(10, heapPtr | 0);
    } else if (want >= 4096 && want <= limit) {
      heapPtr = want;
      writeReg(10, want | 0);
    } else {
      writeReg(10, heapPtr | 0);
    }
  } else if (nr === 172 || nr === 173) {
    writeReg(10, 1);
  } else if (nr === 174 || nr === 175 || nr === 176 || nr === 177) {
    writeReg(10, 0);
  } else if (nr === 96) {
    // set_tid_address: return the caller's tid.
    writeReg(10, 1);
  } else if (nr === 222) {
    // mmap: anonymous mappings come from the fixed guest heap.
    const want = readReg(10) >>> 0;
    const len = readReg(11) >>> 0;
    const flags = readReg(13) >>> 0;
    if (len === 0) {
      writeReg(10, -22);
    } else {
      const rounded = Math.floor((len + 4095) / 4096) * 4096;
      let addr = want;
      if ((flags & 16) === 0 || addr === 0) {
        addr = Math.floor((heapPtr + 4095) / 4096) * 4096;
      }
      if (addr < 4096 || addr + rounded > stackTop - 4096) {
        writeReg(10, -12);
      } else {
        zeroGuest(addr, rounded);
        if ((flags & 16) === 0) {
          heapPtr = addr + rounded;
        }
        writeReg(10, addr | 0);
      }
    }
  } else if (nr === 215 || nr === 226 || nr === 233 || nr === 124) {
    // munmap, mprotect, madvise, sched_yield
    writeReg(10, 0);
  } else if (nr === 56) {
    // openat: no filesystem
    writeReg(10, -2);
  } else if (nr === 57) {
    // close
    writeReg(10, 0);
  } else if (nr === 169) {
    // gettimeofday: deterministic zero time
    if (readReg(10) !== 0) {
      zeroGuest(readReg(10) >>> 0, 8);
    }
    writeReg(10, 0);
  } else if (nr === 113) {
    // clock_gettime: deterministic zero time
    zeroGuest(readReg(11) >>> 0, 8);
    writeReg(10, 0);
  } else if (nr === 160) {
    // uname: zeroed utsname
    writeReg(10, zeroGuest(readReg(10) >>> 0, 390));
  } else if (nr === 278) {
    // getrandom: deterministic zero bytes
    const n = readReg(11) >>> 0;
    const z = zeroGuest(readReg(10) >>> 0, n);
    if (z === 0) {
      writeReg(10, n | 0);
    } else {
      writeReg(10, z);
    }
  } else if (nr === 98 || nr === 167 || nr === 99) {
    // futex (single hart), prctl, set_robust_list
    writeReg(10, 0);
  } else if (nr === 132 || nr === 134 || nr === 135) {
    // sigaltstack, rt_sigaction, rt_sigprocmask
    writeReg(10, 0);
  } else if (nr === 123) {
    // sched_getaffinity: report one CPU
    zeroGuest(readReg(12) >>> 0, readReg(11) >>> 0);
    writeReg(10, readReg(11) | 0);
  } else if (nr === 178) {
    writeReg(10, 1);
  } else if (nr === 173) {
    writeReg(10, 1);
  } else {
    // ENOSYS
    writeReg(10, -38);
  }
}

// ---------------------------------------------------------------------------
// Compressed-instruction expansion helpers
// ---------------------------------------------------------------------------

function cEncI(imm: number, rs1: number, f3: number, rd: number, opcode: number): number {
  return (((imm & 4095) << 20) + ((rs1 & 31) << 15) + ((f3 & 7) << 12) + ((rd & 31) << 7) + opcode) | 0;
}

function cEncR(f7: number, rs2: number, rs1: number, f3: number, rd: number): number {
  return (((f7 & 127) << 25) + ((rs2 & 31) << 20) + ((rs1 & 31) << 15) + ((f3 & 7) << 12) + ((rd & 31) << 7) + 0x33) | 0;
}

function cEncS(imm: number, rs2: number, rs1: number, f3: number): number {
  const u = imm & 4095;
  return ((((u >>> 5) & 127) << 25) + ((rs2 & 31) << 20) + ((rs1 & 31) << 15) + ((f3 & 7) << 12) + ((u & 31) << 7) + 0x23) | 0;
}

function cEncB(imm: number, rs1: number, rs2: number, f3: number): number {
  const u = imm & 8191;
  return ((((u >>> 12) & 1) << 31) + (((u >>> 5) & 63) << 25) + ((rs2 & 31) << 20) + ((rs1 & 31) << 15) + ((f3 & 7) << 12) + (((u >>> 1) & 15) << 8) + (((u >>> 11) & 1) << 7) + 0x63) | 0;
}

function cEncJ(imm: number, rd: number): number {
  const u = imm & 0x1fffff;
  return ((((u >>> 20) & 1) << 31) + (((u >>> 1) & 1023) << 21) + (((u >>> 11) & 1) << 20) + (((u >>> 12) & 255) << 12) + ((rd & 31) << 7) + 0x6f) | 0;
}

function cEncU(imm: number, rd: number): number {
  return ((((imm >>> 12) & 0xfffff) << 12) + ((rd & 31) << 7) + 0x37) | 0;
}

// ---------------------------------------------------------------------------
// User-mode CSRs (Zicsr read side only; no F/D state)
// ---------------------------------------------------------------------------

function readCsr(addr: number): number {
  let v = 0;
  // cycle, time and instret are readable from user mode.  Use the retired
  // instruction count as a deterministic clock so runs are reproducible.
  if (addr === 0xc00 || addr === 0xc01 || addr === 0xc02) {
    v = steps | 0;
  } else {
    setFault(2);
  }
  return v;
}

function writeCsr(addr: number, value: number): void {
  // Writable user CSRs here belong to F/D, which this core does not implement.
  setFault(2);
}

// ---------------------------------------------------------------------------
// CPU
// ---------------------------------------------------------------------------

// The decode/execute body is inlined into the onStart loop below to avoid a
// custom-procedure frame allocation for every guest instruction.

// ---------------------------------------------------------------------------
// Entry
// ---------------------------------------------------------------------------

function finish(): void {
  appendList("result", exitCode | 0);
  appendList("result", steps | 0);
  appendList("result", errorCode | 0);
  appendList("result", faultPc >>> 0);
  appendList("result", pc >>> 0);
  appendList("result", syscallCount | 0);
  appendList("result", lastSyscall | 0);
  appendList("result", faulted | 0);
  if (outText.length > 0) {
    consoleLog(outText);
    say(outText);
    showVariable("outText");
  }
}

onStart(() => {
  warp(() => {
    ensureLists();
    resetState();
    while (halted === 0) {
      if (steps >= maxSteps) {
        errorCode = 99;
        faultPc = pc >>> 0;
        halted = 1;
      } else {
        curPc = pc >>> 0;
        let word = 0;
        let cImm = 0;
        let cUimm = 0;
        instrLen = 4;
        let half = 0;
        const hu = curPc >>> 0;
        if ((hu & 1) !== 0) {
          setFault(0);
        } else if (hu > MEM_BYTES - 2) {
          setFault(1);
        } else {
          const hw = listItem<number>("mem", "any", (hu >>> 2) + 1) | 0;
          half = (hw >>> ((hu & 3) * 8)) & 65535;
        }
        if (halted === 0) {
          if ((half & 3) !== 3) {
            // 16-bit compressed instruction: expand to a canonical 32-bit
            // instruction, then reuse the normal decoder.  instrLen keeps
            // link addresses at PC+2.
            instrLen = 2;
            const c = half;
            const cOp = c & 3;
            const cF3 = (c >>> 13) & 7;
            const cRd = (c >>> 7) & 31;
            const cRs2 = (c >>> 2) & 31;
            const cRdP = ((c >>> 2) & 7) + 8;
            const cRs1P = ((c >>> 7) & 7) + 8;
            const cRs2P = ((c >>> 2) & 7) + 8;

            if (cOp === 0) {
              if (cF3 === 0) {
                // C.ADDI4SPN
                cImm = (((c >>> 11) & 3) << 4) + (((c >>> 7) & 15) << 6) + (((c >>> 6) & 1) << 2) + (((c >>> 5) & 1) << 3);
                if (cImm !== 0) {
                  word = cEncI(cImm, 2, 0, cRdP, 0x13);
                }
              } else if (cF3 === 2) {
                // C.LW
                cUimm = (((c >>> 10) & 7) << 3) + (((c >>> 6) & 1) << 2) + (((c >>> 5) & 1) << 6);
                word = cEncI(cUimm, cRs1P, 2, cRdP, 0x03);
              } else if (cF3 === 6) {
                // C.SW
                cUimm = (((c >>> 10) & 7) << 3) + (((c >>> 6) & 1) << 2) + (((c >>> 5) & 1) << 6);
                word = cEncS(cUimm, ((c >>> 2) & 7) + 8, cRs1P, 2);
              }
            } else if (cOp === 1) {
              if (cF3 === 0) {
                // C.NOP / C.ADDI
                cImm = (((c >>> 12) & 1) << 5) + ((c >>> 2) & 31);
                cImm = (cImm << 26) >> 26;
                word = cEncI(cImm, cRd, 0, cRd, 0x13);
              } else if (cF3 === 1) {
                // C.JAL
                cImm = (((c >>> 12) & 1) << 11) + (((c >>> 11) & 1) << 4) + (((c >>> 9) & 3) << 8) + (((c >>> 8) & 1) << 10) + (((c >>> 7) & 1) << 6) + (((c >>> 6) & 1) << 7) + (((c >>> 3) & 7) << 1) + (((c >>> 2) & 1) << 5);
                cImm = (cImm << 20) >> 20;
                word = cEncJ(cImm, 1);
              } else if (cF3 === 2) {
                // C.LI
                cImm = (((c >>> 12) & 1) << 5) + ((c >>> 2) & 31);
                cImm = (cImm << 26) >> 26;
                word = cEncI(cImm, 0, 0, cRd, 0x13);
              } else if (cF3 === 3) {
                if (cRd === 2) {
                  // C.ADDI16SP
                  cImm = (((c >>> 12) & 1) << 9) + (((c >>> 6) & 1) << 4) + (((c >>> 5) & 1) << 6) + (((c >>> 3) & 3) << 7) + (((c >>> 2) & 1) << 5);
                  cImm = (cImm << 22) >> 22;
                  if (cImm !== 0) {
                    word = cEncI(cImm, 2, 0, 2, 0x13);
                  }
                } else if (cRd !== 0) {
                  // C.LUI
                  cImm = (((c >>> 12) & 1) << 17) + (((c >>> 2) & 31) << 12);
                  cImm = (cImm << 14) >> 14;
                  word = cEncU(cImm, cRd);
                }
              } else if (cF3 === 4) {
                const cF2 = (c >>> 10) & 3;
                cUimm = ((c >>> 2) & 31) + (((c >>> 12) & 1) << 5);
                if (cF2 === 0) {
                  // C.SRLI (shamt[5] must be zero on RV32)
                  if ((c & 0x1000) === 0) {
                    word = cEncI(cUimm, cRs1P, 5, cRs1P, 0x13);
                  }
                } else if (cF2 === 1) {
                  // C.SRAI
                  if ((c & 0x1000) === 0) {
                    word = cEncI(0x400 + cUimm, cRs1P, 5, cRs1P, 0x13);
                  }
                } else if (cF2 === 2) {
                  // C.ANDI
                  cImm = (((c >>> 12) & 1) << 5) + ((c >>> 2) & 31);
                  cImm = (cImm << 26) >> 26;
                  word = cEncI(cImm, cRs1P, 7, cRs1P, 0x13);
                } else if ((c & 0x1000) === 0) {
                  // C.SUB / C.XOR / C.OR / C.AND
                  const cF = (c >>> 5) & 3;
                  if (cF === 0) {
                    word = cEncR(0x20, cRs2P, cRs1P, 0, cRs1P);
                  } else if (cF === 1) {
                    word = cEncR(0, cRs2P, cRs1P, 4, cRs1P);
                  } else if (cF === 2) {
                    word = cEncR(0, cRs2P, cRs1P, 6, cRs1P);
                  } else {
                    word = cEncR(0, cRs2P, cRs1P, 7, cRs1P);
                  }
                }
              } else if (cF3 === 5) {
                // C.J
                cImm = (((c >>> 12) & 1) << 11) + (((c >>> 11) & 1) << 4) + (((c >>> 9) & 3) << 8) + (((c >>> 8) & 1) << 10) + (((c >>> 7) & 1) << 6) + (((c >>> 6) & 1) << 7) + (((c >>> 3) & 7) << 1) + (((c >>> 2) & 1) << 5);
                cImm = (cImm << 20) >> 20;
                word = cEncJ(cImm, 0);
              } else {
                // C.BEQZ / C.BNEZ
                cImm = (((c >>> 12) & 1) << 8) + (((c >>> 10) & 3) << 3) + (((c >>> 5) & 3) << 6) + (((c >>> 3) & 3) << 1) + (((c >>> 2) & 1) << 5);
                cImm = (cImm << 23) >> 23;
                if (cF3 === 6) {
                  word = cEncB(cImm, cRs1P, 0, 0);
                } else {
                  word = cEncB(cImm, cRs1P, 0, 1);
                }
              }
            } else if (cOp === 2) {
              if (cF3 === 0) {
                // C.SLLI
                cUimm = ((c >>> 2) & 31) + (((c >>> 12) & 1) << 5);
                if ((c & 0x1000) === 0 && cRd !== 0) {
                  word = cEncI(cUimm, cRd, 1, cRd, 0x13);
                }
              } else if (cF3 === 2) {
                // C.LWSP
                if (cRd !== 0) {
                  cUimm = (((c >>> 12) & 1) << 5) + (((c >>> 4) & 7) << 2) + (((c >>> 2) & 3) << 6);
                  word = cEncI(cUimm, 2, 2, cRd, 0x03);
                }
              } else if (cF3 === 4) {
                if ((c & 0x1000) === 0) {
                  if (cRs2 === 0) {
                    // C.JR
                    if (cRd !== 0) {
                      word = cEncI(0, cRd, 0, 0, 0x67);
                    }
                  } else if (cRd !== 0) {
                    // C.MV
                    word = cEncR(0, cRs2, 0, 0, cRd);
                  }
                } else if (cRs2 === 0) {
                  if (cRd === 0) {
                    // C.EBREAK
                    word = 0x00100073;
                  } else {
                    // C.JALR
                    word = cEncI(0, cRd, 0, 1, 0x67);
                  }
                } else if (cRd !== 0) {
                  // C.ADD
                  word = cEncR(0, cRs2, cRd, 0, cRd);
                }
              } else if (cF3 === 6) {
                // C.SWSP
                cUimm = (((c >>> 9) & 15) << 2) + (((c >>> 7) & 3) << 6);
                word = cEncS(cUimm, cRs2, 2, 2);
              }
            }
            if (word === 0 && halted === 0) {
              setFault(2);
            }
          } else if (curPc > MEM_BYTES - 4) {
            setFault(1);
          } else {
            const w0 = listItem<number>("mem", "any", (curPc >>> 2) + 1) | 0;
            const lane = curPc & 3;
            if (lane === 0) {
              word = w0;
            } else {
              const w1 = listItem<number>("mem", "any", (curPc >>> 2) + 2) | 0;
              word = ((w0 >>> 16) | (w1 << 16)) | 0;
            }
          }
        }
        if (halted === 0) {
          insn = word;
          pc = (curPc + instrLen) >>> 0;
          steps = steps + 1;

          const opcode = insn & 127;
          const rdN = (insn >>> 7) & 31;
          const funct3 = (insn >>> 12) & 7;
          const rs1 = (insn >>> 15) & 31;
          const rs2 = (insn >>> 20) & 31;
          const funct7 = (insn >>> 25) & 127;

          if (opcode === 0x37) {
            // LUI
            writeReg(rdN, (insn >>> 12) << 12);
          } else if (opcode === 0x17) {
            // AUIPC
            writeReg(rdN, (curPc + ((insn >>> 12) << 12)) >>> 0);
          } else if (opcode === 0x6f) {
            // JAL
            const imm = (((insn >>> 31) & 1) << 20) | (((insn >>> 21) & 1023) << 1) | (((insn >>> 20) & 1) << 11) | (((insn >>> 12) & 255) << 12);
            const simm = (imm << 11) >> 11;
            const ret = (curPc + instrLen) >>> 0;
            const target = (curPc + simm) >>> 0;
            writeReg(rdN, ret);
            pc = target;
          } else if (opcode === 0x67) {
            // JALR
            const imm = insn >> 20;
            const target = (readReg(rs1) + imm) >>> 1 << 1;
            const ret = (curPc + instrLen) >>> 0;
            writeReg(rdN, ret);
            pc = target >>> 0;
          } else if (opcode === 0x63) {
            // Branches
            const imm = (((insn >>> 31) & 1) << 12) | (((insn >>> 7) & 1) << 11) | (((insn >>> 25) & 63) << 5) | (((insn >>> 8) & 15) << 1);
            const simm = (imm << 19) >> 19;
            const a = readReg(rs1) | 0;
            const b = readReg(rs2) | 0;
            let take = 0;
            if (funct3 === 0) {
              take = a === b ? 1 : 0;
            } else if (funct3 === 1) {
              take = a !== b ? 1 : 0;
            } else if (funct3 === 4) {
              take = a < b ? 1 : 0;
            } else if (funct3 === 5) {
              take = a >= b ? 1 : 0;
            } else if (funct3 === 6) {
              take = (a >>> 0) < (b >>> 0) ? 1 : 0;
            } else if (funct3 === 7) {
              take = (a >>> 0) >= (b >>> 0) ? 1 : 0;
            } else {
              setFault(2);
            }
            if (take === 1) {
              pc = (curPc + simm) >>> 0;
            }
          } else if (opcode === 0x03) {
            // Loads
            const imm = insn >> 20;
            const addr = (readReg(rs1) + imm) >>> 0;
            let lv = 0;
            if (funct3 === 0) {
              lv = loadByte(addr);
              if (faulted === 0) {
                writeReg(rdN, (lv << 24) >> 24);
              }
            } else if (funct3 === 1) {
              lv = loadHalf(addr);
              if (faulted === 0) {
                writeReg(rdN, (lv << 16) >> 16);
              }
            } else if (funct3 === 2) {
              lv = loadWord(addr);
              if (faulted === 0) {
                writeReg(rdN, lv);
              }
            } else if (funct3 === 4) {
              lv = loadByte(addr);
              if (faulted === 0) {
                writeReg(rdN, lv);
              }
            } else if (funct3 === 5) {
              lv = loadHalf(addr);
              if (faulted === 0) {
                writeReg(rdN, lv);
              }
            } else {
              setFault(2);
            }
          } else if (opcode === 0x23) {
            // Stores
            const imm = ((insn >> 25) << 5) + ((insn >>> 7) & 31);
            const addr = (readReg(rs1) + imm) >>> 0;
            const val = readReg(rs2);
            if (funct3 === 0) {
              storeByte(addr, val);
            } else if (funct3 === 1) {
              storeHalf(addr, val);
            } else if (funct3 === 2) {
              storeWord(addr, val);
            } else {
              setFault(2);
            }
          } else if (opcode === 0x13) {
            // OP-IMM
            const imm = insn >> 20;
            const a = readReg(rs1) | 0;
            if (funct3 === 0) {
              writeReg(rdN, (a + imm) | 0);
            } else if (funct3 === 2) {
              writeReg(rdN, a < imm ? 1 : 0);
            } else if (funct3 === 3) {
              writeReg(rdN, (a >>> 0) < (imm >>> 0) ? 1 : 0);
            } else if (funct3 === 4) {
              writeReg(rdN, (a ^ imm) | 0);
            } else if (funct3 === 6) {
              writeReg(rdN, (a | imm) | 0);
            } else if (funct3 === 7) {
              writeReg(rdN, (a & imm) | 0);
            } else if (funct3 === 1) {
              writeReg(rdN, (a << (rs2 & 31)) | 0);
            } else if (funct3 === 5) {
              if (funct7 === 0) {
                writeReg(rdN, (a >>> (rs2 & 31)) | 0);
              } else if (funct7 === 32) {
                writeReg(rdN, (a >> (rs2 & 31)) | 0);
              } else {
                setFault(2);
              }
            } else {
              setFault(2);
            }
          } else if (opcode === 0x33) {
            // OP / OP-M
            const a = readReg(rs1) | 0;
            const b = readReg(rs2) | 0;
            if (funct7 === 0) {
              if (funct3 === 0) {
                writeReg(rdN, (a + b) | 0);
              } else if (funct3 === 1) {
                writeReg(rdN, (a << (b & 31)) | 0);
              } else if (funct3 === 2) {
                writeReg(rdN, a < b ? 1 : 0);
              } else if (funct3 === 3) {
                writeReg(rdN, (a >>> 0) < (b >>> 0) ? 1 : 0);
              } else if (funct3 === 4) {
                writeReg(rdN, (a ^ b) | 0);
              } else if (funct3 === 5) {
                writeReg(rdN, (a >>> (b & 31)) | 0);
              } else if (funct3 === 6) {
                writeReg(rdN, (a | b) | 0);
              } else if (funct3 === 7) {
                writeReg(rdN, (a & b) | 0);
              } else {
                setFault(2);
              }
            } else if (funct7 === 32) {
              if (funct3 === 0) {
                writeReg(rdN, (a - b) | 0);
              } else if (funct3 === 5) {
                writeReg(rdN, (a >> (b & 31)) | 0);
              } else {
                setFault(2);
              }
            } else if (funct7 === 1) {
              if (funct3 === 0) {
                writeReg(rdN, mulLow(a, b));
              } else if (funct3 === 1) {
                writeReg(rdN, mulHighS(a, b));
              } else if (funct3 === 2) {
                writeReg(rdN, mulHighSU(a, b));
              } else if (funct3 === 3) {
                writeReg(rdN, mulHighU(a, b));
              } else if (funct3 === 4) {
                writeReg(rdN, divS(a, b));
              } else if (funct3 === 5) {
                writeReg(rdN, divU(a, b));
              } else if (funct3 === 6) {
                writeReg(rdN, remS(a, b));
              } else if (funct3 === 7) {
                writeReg(rdN, remU(a, b));
              } else {
                setFault(2);
              }
            } else {
              setFault(2);
            }
          } else if (opcode === 0x2f) {
            // RV32A: LR.W / SC.W / AMO*.W.  Single hart, so every AMO is
            // naturally atomic; aq/rl bits are accepted and ignored.
            if (funct3 !== 2) {
              setFault(2);
            } else {
              const funct5 = (insn >>> 27) & 31;
              const addr = readReg(rs1) >>> 0;
              const src = readReg(rs2);
              let old = 0;
              if (funct5 === 2) {
                // LR.W
                if ((addr & 3) !== 0) {
                  setFault(4);
                } else if (addr > MEM_BYTES - 4) {
                  setFault(5);
                } else {
                  old = listItem<number>("mem", "any", (addr >>> 2) + 1) | 0;
                  resvValid = 1;
                  resvAddr = addr;
                  if (rdN !== 0) {
                    writeReg(rdN, old);
                  }
                }
              } else if (funct5 === 3) {
                // SC.W
                if ((addr & 3) !== 0) {
                  setFault(6);
                } else if (addr > MEM_BYTES - 4) {
                  setFault(7);
                } else {
                  let ok = 0;
                  if (resvValid !== 0 && resvAddr === addr) {
                    ok = 1;
                    replaceListItem("mem", "any", (addr >>> 2) + 1, src | 0);
                  }
                  resvValid = 0;
                  let rdv = 1;
                  if (ok === 1) {
                    rdv = 0;
                  }
                  if (rdN !== 0) {
                    writeReg(rdN, rdv);
                  }
                }
              } else {
                // AMO*.W
                if ((addr & 3) !== 0) {
                  setFault(6);
                } else if (addr > MEM_BYTES - 4) {
                  setFault(7);
                } else {
                  const idx = (addr >>> 2) + 1;
                  old = listItem<number>("mem", "any", idx) | 0;
                  let nv = old;
                  if (funct5 === 0) {
                    nv = (old + src) | 0;
                  } else if (funct5 === 1) {
                    nv = src;
                  } else if (funct5 === 4) {
                    nv = (old ^ src) | 0;
                  } else if (funct5 === 8) {
                    nv = (old | src) | 0;
                  } else if (funct5 === 12) {
                    nv = (old & src) | 0;
                  } else if (funct5 === 16) {
                    nv = (old | 0) < (src | 0) ? old : src;
                  } else if (funct5 === 20) {
                    nv = (old | 0) > (src | 0) ? old : src;
                  } else if (funct5 === 24) {
                    nv = (old >>> 0) < (src >>> 0) ? old : src;
                  } else if (funct5 === 28) {
                    nv = (old >>> 0) > (src >>> 0) ? old : src;
                  } else {
                    setFault(2);
                  }
                  if (faulted === 0) {
                    replaceListItem("mem", "any", idx, nv | 0);
                    resvValid = 0;
                    if (rdN !== 0) {
                      writeReg(rdN, old);
                    }
                  }
                }
              }
            }
          } else if (opcode === 0x0f) {
            // FENCE / FENCE.I: uniprocessor, no-op.
          } else if (opcode === 0x73) {
            // SYSTEM
            if (funct3 === 0) {
              if (insn === 115) {
                doSyscall();
              } else if (insn === 1048691) {
                setFault(3);
              } else {
                setFault(2);
              }
            } else if (funct3 === 1 || funct3 === 2 || funct3 === 3) {
              // CSRRW / CSRRS / CSRRC
              const csr = insn >>> 20;
              if (funct3 === 1) {
                // CSRRW always writes; every writable CSR in this core is absent
                // or read-only, so the instruction traps without changing rd.
                writeCsr(csr, readReg(rs1));
              } else if (rs1 !== 0) {
                // Write attempt on cycle/time/instret is illegal.
                setFault(2);
              } else {
                const old = readCsr(csr);
                if (halted === 0 && rdN !== 0) {
                  writeReg(rdN, old);
                }
              }
            } else if (funct3 === 5 || funct3 === 6 || funct3 === 7) {
              // CSRRWI / CSRRSI / CSRRCI
              const csr = insn >>> 20;
              if (funct3 === 5) {
                writeCsr(csr, rs1);
              } else if (rs1 !== 0) {
                setFault(2);
              } else {
                const old = readCsr(csr);
                if (halted === 0 && rdN !== 0) {
                  writeReg(rdN, old);
                }
              }
            } else {
              setFault(2);
            }
          } else {
            setFault(2);
          }
        }
      }
    }
    finish();
  });
});
