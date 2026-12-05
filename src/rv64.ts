// RV64IM user-mode interpreter, written in the NekoC TypeScript subset.
//
// This is the first RV64 milestone: RV64I + M, 64-bit register pairs stored in
// one Kitten list (lo at 2*n, hi at 2*n+1), 128 KiB guest memory and a small
// Linux/RISC-V syscall subset.  RV64A/C are not in this file yet.
//
// The guest image is injected by tools/mkcase64.py; there is no runtime ELF
// parser.  The main loop is inlined to avoid a custom-procedure frame per
// instruction.

const MEM_BYTES = 131072;
const MEM_WORDS = 32768;
const DEFAULT_ENTRY = 65536;
const DEFAULT_MAX_STEPS = 300000;
const DEFAULT_STACK_TOP = 131072;
const DEFAULT_HEAP_BASE = 98304;
const ASCII = " !\"#$%&'()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_`abcdefghijklmnopqrstuvwxyz{|}~";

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
let stdinPos = 0;
let resvValid = 0;
let resvLo = 0;
let resvHi = 0;
let instrLen = 4;

// Arithmetic helpers publish their 64-bit result here.
let outLo = 0;
let outHi = 0;
let m0Lo = 0;
let m0Hi = 0;
let m1Lo = 0;
let m1Hi = 0;
let qLo = 0;
let qHi = 0;
let rLo = 0;
let rHi = 0;

function ensureLists(): void {
  let i = 0;
  if (listLength("mem") < MEM_WORDS) {
    i = listLength("mem");
    while (i < MEM_WORDS) {
      appendList("mem", 0);
      i = i + 1;
    }
  }
  if (listLength("regs") < 64) {
    i = listLength("regs");
    while (i < 64) {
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

function rlo(n: number): number {
  if (n === 0) {
    return 0;
  }
  return listItem<number>("regs", "any", 2 * (n & 31) + 1) | 0;
}

function rhi(n: number): number {
  if (n === 0) {
    return 0;
  }
  return listItem<number>("regs", "any", 2 * (n & 31) + 2) | 0;
}

function wlo(n: number, v: number): void {
  if (n !== 0) {
    replaceListItem("regs", "any", 2 * (n & 31) + 1, v | 0);
  }
}

function whi(n: number, v: number): void {
  if (n !== 0) {
    replaceListItem("regs", "any", 2 * (n & 31) + 2, v | 0);
  }
}

function wr64(n: number, lo: number, hi: number): void {
  if (n !== 0) {
    replaceListItem("regs", "any", 2 * (n & 31) + 1, lo | 0);
    replaceListItem("regs", "any", 2 * (n & 31) + 2, hi | 0);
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
  stdinPos = 0;
  resvValid = 0;
  resvLo = 0;
  resvHi = 0;
  instrLen = 4;

  let i = 0;
  while (i < 64) {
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
  wlo(2, (stackTop - 16) >>> 0);
  whi(2, 0);
}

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
    v = listItem<number>("mem", "any", (u >>> 2) + 1) | 0;
  }
  return v;
}

function loadByte(alo: number, ahi: number): number {
  let v = 0;
  const u = alo >>> 0;
  if (ahi !== 0 || u > MEM_BYTES - 1) {
    setFault(5);
  } else {
    const w = listItem<number>("mem", "any", (u >>> 2) + 1) | 0;
    v = (w >>> ((u & 3) * 8)) & 255;
  }
  return v;
}

function loadHalf(alo: number, ahi: number): number {
  let v = 0;
  const u = alo >>> 0;
  if ((u & 1) !== 0) {
    setFault(4);
  } else if (ahi !== 0 || u > MEM_BYTES - 2) {
    setFault(5);
  } else {
    const w = listItem<number>("mem", "any", (u >>> 2) + 1) | 0;
    v = (w >>> ((u & 3) * 8)) & 65535;
  }
  return v;
}

function loadWordRaw(alo: number, ahi: number, aligned: number): number {
  let v = 0;
  const u = alo >>> 0;
  if (aligned !== 0 && (u & 3) !== 0) {
    setFault(4);
  } else if (ahi !== 0 || u > MEM_BYTES - 4) {
    setFault(5);
  } else {
    v = listItem<number>("mem", "any", (u >>> 2) + 1) | 0;
  }
  return v;
}

function storeByte(alo: number, ahi: number, value: number): void {
  resvValid = 0;
  const u = alo >>> 0;
  if (ahi !== 0 || u > MEM_BYTES - 1) {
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

function storeHalf(alo: number, ahi: number, value: number): void {
  resvValid = 0;
  const u = alo >>> 0;
  if (ahi !== 0) {
    setFault(7);
  } else if ((u & 1) !== 0) {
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

function storeWord(alo: number, ahi: number, value: number, aligned: number): void {
  resvValid = 0;
  const u = alo >>> 0;
  if (ahi !== 0 || u > MEM_BYTES - 4) {
    setFault(7);
  } else if (aligned !== 0 && (u & 3) !== 0) {
    setFault(6);
  } else {
    replaceListItem("mem", "any", (u >>> 2) + 1, value | 0);
  }
}

// ---------------------------------------------------------------------------
// 64-bit arithmetic (results in outLo/outHi, m0Lo..m1Hi, qLo..rHi)
// ---------------------------------------------------------------------------

function add64(alo: number, ahi: number, blo: number, bhi: number): void {
  const l = (alo >>> 0) + (blo >>> 0);
  outLo = l | 0;
  outHi = (ahi + bhi + Math.floor(l / 4294967296)) | 0;
}

function sub64(alo: number, ahi: number, blo: number, bhi: number): void {
  let borrow = 0;
  if ((alo >>> 0) < (blo >>> 0)) {
    borrow = 1;
  }
  outLo = ((alo >>> 0) - (blo >>> 0)) | 0;
  outHi = (ahi - bhi - borrow) | 0;
}

function neg64(lo: number, hi: number): void {
  outLo = (-lo) | 0;
  let h = -hi - 1;
  if (lo === 0) {
    h = -hi;
  }
  outHi = h | 0;
}

function abs64(lo: number, hi: number): void {
  if (hi < 0) {
    neg64(lo, hi);
  } else {
    outLo = lo | 0;
    outHi = hi | 0;
  }
}

function sll64(lo: number, hi: number, sh: number): void {
  const s = sh & 63;
  if (s === 0) {
    outLo = lo | 0;
    outHi = hi | 0;
  } else if (s < 32) {
    outLo = (lo << s) | 0;
    outHi = ((hi << s) | (lo >>> (32 - s))) | 0;
  } else if (s === 32) {
    outLo = 0;
    outHi = lo | 0;
  } else {
    outLo = 0;
    outHi = (lo << (s - 32)) | 0;
  }
}

function srl64(lo: number, hi: number, sh: number): void {
  const s = sh & 63;
  if (s === 0) {
    outLo = lo | 0;
    outHi = hi | 0;
  } else if (s < 32) {
    outLo = ((lo >>> s) | (hi << (32 - s))) | 0;
    outHi = (hi >>> s) | 0;
  } else if (s === 32) {
    outLo = hi | 0;
    outHi = 0;
  } else {
    outLo = (hi >>> (s - 32)) | 0;
    outHi = 0;
  }
}

function sar64(lo: number, hi: number, sh: number): void {
  const s = sh & 63;
  if (s === 0) {
    outLo = lo | 0;
    outHi = hi | 0;
  } else if (s < 32) {
    outLo = ((lo >>> s) | (hi << (32 - s))) | 0;
    outHi = (hi >> s) | 0;
  } else if (s === 32) {
    outLo = hi | 0;
    outHi = (hi >> 31) | 0;
  } else {
    outLo = (hi >> (s - 32)) | 0;
    outHi = (hi >> 31) | 0;
  }
}

function slt64(alo: number, ahi: number, blo: number, bhi: number): number {
  let r = 0;
  if (ahi < bhi) {
    r = 1;
  } else if (ahi === bhi) {
    if ((alo >>> 0) < (blo >>> 0)) {
      r = 1;
    }
  }
  return r;
}

function sltu64(alo: number, ahi: number, blo: number, bhi: number): number {
  let r = 0;
  if ((ahi >>> 0) < (bhi >>> 0)) {
    r = 1;
  } else if (ahi === bhi) {
    if ((alo >>> 0) < (blo >>> 0)) {
      r = 1;
    }
  }
  return r;
}

function mul32Low(a: number, b: number): number {
  const a0 = a & 65535;
  const a1 = (a >>> 16) & 65535;
  const b0 = b & 65535;
  const b1 = (b >>> 16) & 65535;
  const p0 = a0 * b0;
  const p1 = a0 * b1 + a1 * b0;
  const mid = (p0 >>> 16) + (p1 & 65535);
  return ((p0 & 65535) + ((mid & 65535) << 16)) | 0;
}

function mul32HighU(a: number, b: number): number {
  const a0 = a & 65535;
  const a1 = (a >>> 16) & 65535;
  const b0 = b & 65535;
  const b1 = (b >>> 16) & 65535;
  const p0 = a0 * b0;
  const p1 = a0 * b1 + a1 * b0;
  const p2 = a1 * b1;
  const c1 = Math.floor(p1 / 65536);
  const r1 = p1 - c1 * 65536;
  const mid = (p0 >>> 16) + r1;
  const carry = Math.floor(mid / 65536);
  return (p2 + c1 + carry) | 0;
}

function u32(x: number): number {
  let r = x;
  if (r < 0) {
    r = r + 4294967296;
  }
  return r;
}

function mul128(alo: number, ahi: number, blo: number, bhi: number): void {
  const p00l = mul32Low(alo, blo);
  const p00h = mul32HighU(alo, blo);
  const p01l = mul32Low(alo, bhi);
  const p01h = mul32HighU(alo, bhi);
  const p10l = mul32Low(ahi, blo);
  const p10h = mul32HighU(ahi, blo);
  const p11l = mul32Low(ahi, bhi);
  const p11h = mul32HighU(ahi, bhi);

  const midSum = u32(p01l) + u32(p10l);
  const midCarry = Math.floor(midSum / 4294967296);
  const midLo = midSum - midCarry * 4294967296;
  // p01+p10 can be 65 bits; midHi may itself carry into the high word.
  const midFull = u32(p01h) + u32(p10h) + midCarry;
  const midHiCarry = Math.floor(midFull / 4294967296);
  const midHi = midFull - midHiCarry * 4294967296;

  const t = u32(p00h) + midLo;
  const c = Math.floor(t / 4294967296);
  m0Lo = p00l;
  m0Hi = t | 0;
  const h = u32(p11l) + midHi + c;
  m1Lo = h | 0;
  m1Hi = (p11h + Math.floor(h / 4294967296) + midHiCarry) | 0;
}

function neg128(lo: number, hi: number): void {
  outLo = (-lo) | 0;
  let h = -hi - 1;
  if (lo === 0) {
    h = -hi;
  }
  outHi = h | 0;
}

function mulhS(alo: number, ahi: number, blo: number, bhi: number): void {
  const neg = (ahi < 0) !== (bhi < 0);
  abs64(alo, ahi);
  const a0 = outLo;
  const a1 = outHi;
  abs64(blo, bhi);
  mul128(a0, a1, outLo, outHi);
  if (neg) {
    neg128(m1Lo, m1Hi);
    m1Lo = outLo;
    m1Hi = outHi;
  }
}

function mulhSU(alo: number, ahi: number, blo: number, bhi: number): void {
  const neg = ahi < 0;
  abs64(alo, ahi);
  const a0 = outLo;
  const a1 = outHi;
  mul128(a0, a1, blo, bhi);
  if (neg) {
    neg128(m1Lo, m1Hi);
    m1Lo = outLo;
    m1Hi = outHi;
  }
}

function divu64(alo: number, ahi: number, blo: number, bhi: number): void {
  if (blo === 0 && bhi === 0) {
    qLo = -1;
    qHi = -1;
    rLo = alo | 0;
    rHi = ahi | 0;
  } else {
    let rl = 0;
    let rh = 0;
    let ql = 0;
    let qh = 0;
    let i = 63;
    while (i >= 0) {
      let bit = 0;
      if (i >= 32) {
        bit = (ahi >>> (i - 32)) & 1;
      } else {
        bit = (alo >>> i) & 1;
      }
      rh = ((rh << 1) | ((rl >>> 31) & 1)) | 0;
      rl = ((rl << 1) | bit) | 0;
      let ge = 0;
      if ((rh >>> 0) > (bhi >>> 0)) {
        ge = 1;
      } else if ((rh >>> 0) === (bhi >>> 0) && (rl >>> 0) >= (blo >>> 0)) {
        ge = 1;
      }
      if (ge === 1) {
        let borrow = 0;
        if ((rl >>> 0) < (blo >>> 0)) {
          borrow = 1;
        }
        rl = ((rl >>> 0) - (blo >>> 0)) | 0;
        rh = (rh - bhi - borrow) | 0;
        if (i >= 32) {
          qh = (qh | (1 << (i - 32))) | 0;
        } else {
          ql = (ql | (1 << i)) | 0;
        }
      }
      i = i - 1;
    }
    qLo = ql;
    qHi = qh;
    rLo = rl;
    rHi = rh;
  }
}

function divS64(alo: number, ahi: number, blo: number, bhi: number): void {
  const negA = ahi < 0;
  const negB = bhi < 0;
  if (blo === 0 && bhi === 0) {
    qLo = -1;
    qHi = -1;
    rLo = alo | 0;
    rHi = ahi | 0;
    return;
  }
  if (ahi === -2147483648 && alo === 0 && bhi === -1 && blo === -1) {
    qLo = 0;
    qHi = -2147483648;
    rLo = 0;
    rHi = 0;
    return;
  }
  abs64(alo, ahi);
  const a0 = outLo;
  const a1 = outHi;
  abs64(blo, bhi);
  divu64(a0, a1, outLo, outHi);
  if (negA !== negB) {
    neg64(qLo, qHi);
    qLo = outLo;
    qHi = outHi;
  }
  if (negA) {
    neg64(rLo, rHi);
    rLo = outLo;
    rHi = outHi;
  }
}

function divU32(a: number, b: number): number {
  const y = b >>> 0;
  let q = 0;
  if (y === 0) {
    q = -1;
  } else {
    q = Math.floor((a >>> 0) / y) >>> 0;
  }
  return q;
}

function divS32(a: number, b: number): number {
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

function remU32(a: number, b: number): number {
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

function remS32(a: number, b: number): number {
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

// ---------------------------------------------------------------------------
// Output and syscalls
// ---------------------------------------------------------------------------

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
        storeByte(u + i, 0, 0);
        i = i + 1;
      }
    }
  }
  return ret;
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
        appendOutputByte(loadByte(u + i, 0));
        i = i + 1;
      }
      ret = n | 0;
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
        storeByte(u + count, 0, ch & 255);
        stdinPos = stdinPos + 1;
        count = count + 1;
      }
      ret = count;
    }
  }
  return ret;
}

function doSyscall(): void {
  const nr = rlo(17) >>> 0;
  lastSyscall = nr;
  syscallCount = syscallCount + 1;
  if (nr === 64) {
    wlo(10, writeGuest(rlo(10) | 0, rlo(11) >>> 0, rlo(12) >>> 0));
    whi(10, 0);
  } else if (nr === 63) {
    wlo(10, readGuest(rlo(10) | 0, rlo(11) >>> 0, rlo(12) >>> 0));
    whi(10, 0);
  } else if (nr === 93 || nr === 94) {
    exitCode = rlo(10) & 255;
    halted = 1;
  } else if (nr === 214) {
    const want = rlo(10) >>> 0;
    const limit = (stackTop - 4096) >>> 0;
    if (want === 0) {
      wlo(10, heapPtr);
      whi(10, 0);
    } else if (want >= 4096 && want <= limit) {
      heapPtr = want;
      wlo(10, want);
      whi(10, 0);
    } else {
      wlo(10, heapPtr);
      whi(10, 0);
    }
  } else if (nr === 172 || nr === 178) {
    wlo(10, 1);
    whi(10, 0);
  } else if (nr === 174 || nr === 175 || nr === 176 || nr === 177) {
    wlo(10, 0);
    whi(10, 0);
  } else if (nr === 96) {
    wlo(10, 1);
    whi(10, 0);
  } else if (nr === 222) {
    // mmap: anonymous mappings from the fixed guest heap
    const want = rlo(10) >>> 0;
    const len = rlo(11) >>> 0;
    const flags = rlo(13) >>> 0;
    if (len === 0) {
      wlo(10, -22);
      whi(10, 0);
    } else {
      const rounded = Math.floor((len + 4095) / 4096) * 4096;
      let addr = want;
      if ((flags & 16) === 0 || addr === 0) {
        addr = Math.floor((heapPtr + 4095) / 4096) * 4096;
      }
      if (addr < 4096 || addr + rounded > stackTop - 4096) {
        wlo(10, -12);
        whi(10, 0);
      } else {
        zeroGuest(addr, rounded);
        if ((flags & 16) === 0) {
          heapPtr = addr + rounded;
        }
        wlo(10, addr | 0);
        whi(10, 0);
      }
    }
  } else if (nr === 215 || nr === 226 || nr === 233 || nr === 124) {
    // munmap, mprotect, madvise, sched_yield
    wlo(10, 0);
    whi(10, 0);
  } else if (nr === 56 || nr === 78) {
    // openat, readlinkat: no filesystem
    wlo(10, -2);
    whi(10, 0);
  } else if (nr === 57) {
    wlo(10, 0);
    whi(10, 0);
  } else if (nr === 169) {
    // gettimeofday: deterministic zero time
    if (rlo(10) !== 0) {
      zeroGuest(rlo(10) >>> 0, 8);
    }
    wlo(10, 0);
    whi(10, 0);
  } else if (nr === 113) {
    // clock_gettime: deterministic zero time
    zeroGuest(rlo(11) >>> 0, 8);
    wlo(10, 0);
    whi(10, 0);
  } else if (nr === 160) {
    // uname: zeroed utsname
    wlo(10, zeroGuest(rlo(10) >>> 0, 390));
    whi(10, 0);
  } else if (nr === 278) {
    // getrandom: deterministic zero bytes
    const n = rlo(11) >>> 0;
    const z = zeroGuest(rlo(10) >>> 0, n);
    if (z === 0) {
      wlo(10, n | 0);
    } else {
      wlo(10, z);
    }
    whi(10, 0);
  } else if (nr === 98 || nr === 167 || nr === 99) {
    // futex (single hart), prctl, set_robust_list
    wlo(10, 0);
    whi(10, 0);
  } else if (nr === 132 || nr === 134 || nr === 135) {
    // sigaltstack, rt_sigaction, rt_sigprocmask
    wlo(10, 0);
    whi(10, 0);
  } else if (nr === 123) {
    // sched_getaffinity
    const size = rlo(11) >>> 0;
    zeroGuest(rlo(12) >>> 0, size);
    wlo(10, size | 0);
    whi(10, 0);
  } else {
    wlo(10, -38);
    whi(10, 0);
  }
  const retLo = rlo(10);
  whi(10, retLo < 0 ? -1 : 0);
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

function cEncR32(f7: number, rs2: number, rs1: number, f3: number, rd: number): number {
  return (((f7 & 127) << 25) + ((rs2 & 31) << 20) + ((rs1 & 31) << 15) + ((f3 & 7) << 12) + ((rd & 31) << 7) + 0x3b) | 0;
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

function readCsr(addr: number): number {
  let v = 0;
  if (addr === 0xc00 || addr === 0xc01 || addr === 0xc02) {
    v = steps | 0;
  } else {
    setFault(2);
  }
  return v;
}

function writeCsr(addr: number, value: number): void {
  setFault(2);
}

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
              } else if (cF3 === 3) {
                // C.LD
                cUimm = (((c >>> 10) & 7) << 3) + (((c >>> 5) & 3) << 6);
                word = cEncI(cUimm, cRs1P, 3, cRdP, 0x03);
              } else if (cF3 === 6) {
                // C.SW
                cUimm = (((c >>> 10) & 7) << 3) + (((c >>> 6) & 1) << 2) + (((c >>> 5) & 1) << 6);
                word = cEncS(cUimm, ((c >>> 2) & 7) + 8, cRs1P, 2);
              } else if (cF3 === 7) {
                // C.SD
                cUimm = (((c >>> 10) & 7) << 3) + (((c >>> 5) & 3) << 6);
                word = cEncS(cUimm, cRs2P, cRs1P, 3);
              }
            } else if (cOp === 1) {
              if (cF3 === 0) {
                // C.NOP / C.ADDI
                cImm = (((c >>> 12) & 1) << 5) + ((c >>> 2) & 31);
                cImm = (cImm << 26) >> 26;
                word = cEncI(cImm, cRd, 0, cRd, 0x13);
              } else if (cF3 === 1) {
                // C.ADDIW (RV64)
                cImm = (((c >>> 12) & 1) << 5) + ((c >>> 2) & 31);
                cImm = (cImm << 26) >> 26;
                if (cRd !== 0) {
                  word = cEncI(cImm, cRd, 0, cRd, 0x1b);
                }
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
                  // C.SRLI
                  word = cEncI(cUimm, cRs1P, 5, cRs1P, 0x13);
                } else if (cF2 === 1) {
                  // C.SRAI
                  word = cEncI(0x400 + cUimm, cRs1P, 5, cRs1P, 0x13);
                } else if (cF2 === 2) {
                  // C.ANDI
                  cImm = (((c >>> 12) & 1) << 5) + ((c >>> 2) & 31);
                  cImm = (cImm << 26) >> 26;
                  word = cEncI(cImm, cRs1P, 7, cRs1P, 0x13);
                } else {
                  const cF = (c >>> 5) & 3;
                  if ((c & 0x1000) === 0) {
                    // C.SUB/XOR/OR/AND
                    if (cF === 0) {
                      word = cEncR(0x20, cRs2P, cRs1P, 0, cRs1P);
                    } else if (cF === 1) {
                      word = cEncR(0, cRs2P, cRs1P, 4, cRs1P);
                    } else if (cF === 2) {
                      word = cEncR(0, cRs2P, cRs1P, 6, cRs1P);
                    } else {
                      word = cEncR(0, cRs2P, cRs1P, 7, cRs1P);
                    }
                  } else if (cF === 0) {
                    word = cEncR32(0x20, cRs2P, cRs1P, 0, cRs1P);
                  } else if (cF === 1) {
                    word = cEncR32(0, cRs2P, cRs1P, 0, cRs1P);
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
                if (cRd !== 0) {
                  word = cEncI(cUimm, cRd, 1, cRd, 0x13);
                }
              } else if (cF3 === 2) {
                // C.LWSP
                if (cRd !== 0) {
                  cUimm = (((c >>> 12) & 1) << 5) + (((c >>> 4) & 7) << 2) + (((c >>> 2) & 3) << 6);
                  word = cEncI(cUimm, 2, 2, cRd, 0x03);
                }
              } else if (cF3 === 3) {
                // C.LDSP
                if (cRd !== 0) {
                  cUimm = (((c >>> 12) & 1) << 5) + (((c >>> 5) & 3) << 3) + (((c >>> 2) & 7) << 6);
                  word = cEncI(cUimm, 2, 3, cRd, 0x03);
                }
              } else if (cF3 === 4) {
                if ((c & 0x1000) === 0) {
                  if (cRs2 === 0) {
                    if (cRd !== 0) {
                      word = cEncI(0, cRd, 0, 0, 0x67);
                    }
                  } else if (cRd !== 0) {
                    word = cEncR(0, cRs2, 0, 0, cRd);
                  }
                } else if (cRs2 === 0) {
                  if (cRd === 0) {
                    word = 0x00100073;
                  } else {
                    word = cEncI(0, cRd, 0, 1, 0x67);
                  }
                } else if (cRd !== 0) {
                  word = cEncR(0, cRs2, cRd, 0, cRd);
                }
              } else if (cF3 === 6) {
                // C.SWSP
                cUimm = (((c >>> 9) & 15) << 2) + (((c >>> 7) & 3) << 6);
                word = cEncS(cUimm, cRs2, 2, 2);
              } else if (cF3 === 7) {
                // C.SDSP
                cUimm = (((c >>> 10) & 7) << 3) + (((c >>> 7) & 7) << 6);
                word = cEncS(cUimm, cRs2, 2, 3);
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
            // LUI: sign-extend the 32-bit upper immediate to 64 bits.
            const v = (insn >>> 12) << 12;
            wr64(rdN, v, v < 0 ? -1 : 0);
          } else if (opcode === 0x17) {
            // AUIPC
            const v = (insn >>> 12) << 12;
            add64(curPc, 0, v, v < 0 ? -1 : 0);
            wr64(rdN, outLo, outHi);
          } else if (opcode === 0x6f) {
            // JAL
            const imm = (((insn >>> 31) & 1) << 20) | (((insn >>> 21) & 1023) << 1) | (((insn >>> 20) & 1) << 11) | (((insn >>> 12) & 255) << 12);
            const simm = (imm << 11) >> 11;
            wr64(rdN, (curPc + instrLen) >>> 0, 0);
            pc = (curPc + simm) >>> 0;
          } else if (opcode === 0x67) {
            // JALR
            const imm = insn >> 20;
            add64(rlo(rs1), rhi(rs1), imm, imm < 0 ? -1 : 0);
            const targetLo = outLo;
            const targetHi = outHi;
            wr64(rdN, (curPc + instrLen) >>> 0, 0);
            if (targetHi !== 0 || (targetLo >>> 0) > MEM_BYTES - 4) {
              setFault(1);
            } else {
              pc = ((targetLo >>> 1) << 1) >>> 0;
            }
          } else if (opcode === 0x63) {
            // Branches
            const imm = (((insn >>> 31) & 1) << 12) | (((insn >>> 7) & 1) << 11) | (((insn >>> 25) & 63) << 5) | (((insn >>> 8) & 15) << 1);
            const simm = (imm << 19) >> 19;
            const alo = rlo(rs1);
            const ahi = rhi(rs1);
            const blo = rlo(rs2);
            const bhi = rhi(rs2);
            let take = 0;
            if (funct3 === 0) {
              if (alo === blo && ahi === bhi) {
                take = 1;
              }
            } else if (funct3 === 1) {
              if (alo !== blo || ahi !== bhi) {
                take = 1;
              }
            } else if (funct3 === 4) {
              take = slt64(alo, ahi, blo, bhi);
            } else if (funct3 === 5) {
              take = 1 - slt64(alo, ahi, blo, bhi);
            } else if (funct3 === 6) {
              take = sltu64(alo, ahi, blo, bhi);
            } else if (funct3 === 7) {
              take = 1 - sltu64(alo, ahi, blo, bhi);
            } else {
              setFault(2);
            }
            if (take === 1) {
              pc = (curPc + simm) >>> 0;
            }
          } else if (opcode === 0x03) {
            // Loads
            const imm = insn >> 20;
            add64(rlo(rs1), rhi(rs1), imm, imm < 0 ? -1 : 0);
            const alo = outLo;
            const ahi = outHi;
            let v = 0;
            if (funct3 === 0) {
              v = loadByte(alo, ahi);
              if (faulted === 0) {
                wr64(rdN, (v << 24) >> 24, v & 128 ? -1 : 0);
              }
            } else if (funct3 === 1) {
              v = loadHalf(alo, ahi);
              if (faulted === 0) {
                wr64(rdN, (v << 16) >> 16, v & 32768 ? -1 : 0);
              }
            } else if (funct3 === 2) {
              v = loadWordRaw(alo, ahi, 1);
              if (faulted === 0) {
                wr64(rdN, v, v < 0 ? -1 : 0);
              }
            } else if (funct3 === 3) {
              if ((alo & 7) !== 0) {
                setFault(4);
              } else if (ahi !== 0 || (alo >>> 0) > MEM_BYTES - 8) {
                setFault(5);
              } else {
                const lo = listItem<number>("mem", "any", (alo >>> 2) + 1) | 0;
                const hi = listItem<number>("mem", "any", (alo >>> 2) + 2) | 0;
                wr64(rdN, lo, hi);
              }
            } else if (funct3 === 4) {
              v = loadByte(alo, ahi);
              if (faulted === 0) {
                wr64(rdN, v, 0);
              }
            } else if (funct3 === 5) {
              v = loadHalf(alo, ahi);
              if (faulted === 0) {
                wr64(rdN, v, 0);
              }
            } else if (funct3 === 6) {
              v = loadWordRaw(alo, ahi, 1);
              if (faulted === 0) {
                wr64(rdN, v, 0);
              }
            } else {
              setFault(2);
            }
          } else if (opcode === 0x23) {
            // Stores
            const imm = ((insn >> 25) << 5) + ((insn >>> 7) & 31);
            add64(rlo(rs1), rhi(rs1), imm, imm < 0 ? -1 : 0);
            const alo = outLo;
            const ahi = outHi;
            const vlo = rlo(rs2);
            const vhi = rhi(rs2);
            if (funct3 === 0) {
              storeByte(alo, ahi, vlo);
            } else if (funct3 === 1) {
              storeHalf(alo, ahi, vlo);
            } else if (funct3 === 2) {
              storeWord(alo, ahi, vlo, 1);
            } else if (funct3 === 3) {
              if ((alo & 7) !== 0) {
                setFault(6);
              } else if (ahi !== 0 || (alo >>> 0) > MEM_BYTES - 8) {
                setFault(7);
              } else {
                resvValid = 0;
                replaceListItem("mem", "any", (alo >>> 2) + 1, vlo | 0);
                replaceListItem("mem", "any", (alo >>> 2) + 2, vhi | 0);
              }
            } else {
              setFault(2);
            }
          } else if (opcode === 0x13) {
            // OP-IMM (RV64: 12-bit immediate, 6-bit shifts)
            const imm = insn >> 20;
            const alo = rlo(rs1);
            const ahi = rhi(rs1);
            if (funct3 === 0) {
              add64(alo, ahi, imm, imm < 0 ? -1 : 0);
              wr64(rdN, outLo, outHi);
            } else if (funct3 === 2) {
              if (slt64(alo, ahi, imm, imm < 0 ? -1 : 0) === 1) {
                wr64(rdN, 1, 0);
              } else {
                wr64(rdN, 0, 0);
              }
            } else if (funct3 === 3) {
              if (sltu64(alo, ahi, imm, imm < 0 ? -1 : 0) === 1) {
                wr64(rdN, 1, 0);
              } else {
                wr64(rdN, 0, 0);
              }
            } else if (funct3 === 4) {
              wr64(rdN, (alo ^ imm) | 0, (ahi ^ (imm < 0 ? -1 : 0)) | 0);
            } else if (funct3 === 6) {
              wr64(rdN, (alo | imm) | 0, (ahi | (imm < 0 ? -1 : 0)) | 0);
            } else if (funct3 === 7) {
              wr64(rdN, (alo & imm) | 0, (ahi & (imm < 0 ? -1 : 0)) | 0);
            } else if (funct3 === 1) {
              const f6 = (insn >>> 26) & 63;
              if (f6 === 0) {
                sll64(alo, ahi, (insn >>> 20) & 63);
                wr64(rdN, outLo, outHi);
              } else {
                setFault(2);
              }
            } else if (funct3 === 5) {
              const f6 = (insn >>> 26) & 63;
              if (f6 === 0) {
                srl64(alo, ahi, (insn >>> 20) & 63);
                wr64(rdN, outLo, outHi);
              } else if (f6 === 16) {
                sar64(alo, ahi, (insn >>> 20) & 63);
                wr64(rdN, outLo, outHi);
              } else {
                setFault(2);
              }
            } else {
              setFault(2);
            }
          } else if (opcode === 0x1b) {
            // OP-IMM-32: ADDIW / SLLIW / SRLIW / SRAIW
            const imm = insn >> 20;
            const alo = rlo(rs1);
            if (funct3 === 0) {
              const v = (alo + imm) | 0;
              wr64(rdN, v, v < 0 ? -1 : 0);
            } else if (funct3 === 1) {
              if (((insn >>> 25) & 127) !== 0) {
                setFault(2);
              } else {
                const v = (alo << ((insn >>> 20) & 31)) | 0;
                wr64(rdN, v, v < 0 ? -1 : 0);
              }
            } else if (funct3 === 5) {
              const f7 = (insn >>> 25) & 127;
              if (f7 === 0) {
                const v = (alo >>> ((insn >>> 20) & 31)) | 0;
                wr64(rdN, v, v < 0 ? -1 : 0);
              } else if (f7 === 32) {
                const v = (alo >> ((insn >>> 20) & 31)) | 0;
                wr64(rdN, v, v < 0 ? -1 : 0);
              } else {
                setFault(2);
              }
            } else {
              setFault(2);
            }
          } else if (opcode === 0x33) {
            // OP / OP-M (64-bit)
            const alo = rlo(rs1);
            const ahi = rhi(rs1);
            const blo = rlo(rs2);
            const bhi = rhi(rs2);
            if (funct7 === 0) {
              if (funct3 === 0) {
                add64(alo, ahi, blo, bhi);
                wr64(rdN, outLo, outHi);
              } else if (funct3 === 1) {
                sll64(alo, ahi, blo & 63);
                wr64(rdN, outLo, outHi);
              } else if (funct3 === 2) {
                wr64(rdN, slt64(alo, ahi, blo, bhi), 0);
              } else if (funct3 === 3) {
                wr64(rdN, sltu64(alo, ahi, blo, bhi), 0);
              } else if (funct3 === 4) {
                wr64(rdN, (alo ^ blo) | 0, (ahi ^ bhi) | 0);
              } else if (funct3 === 5) {
                srl64(alo, ahi, blo & 63);
                wr64(rdN, outLo, outHi);
              } else if (funct3 === 6) {
                wr64(rdN, (alo | blo) | 0, (ahi | bhi) | 0);
              } else if (funct3 === 7) {
                wr64(rdN, (alo & blo) | 0, (ahi & bhi) | 0);
              } else {
                setFault(2);
              }
            } else if (funct7 === 32) {
              if (funct3 === 0) {
                sub64(alo, ahi, blo, bhi);
                wr64(rdN, outLo, outHi);
              } else if (funct3 === 5) {
                sar64(alo, ahi, blo & 63);
                wr64(rdN, outLo, outHi);
              } else {
                setFault(2);
              }
            } else if (funct7 === 1) {
              if (funct3 === 0) {
                mul128(alo, ahi, blo, bhi);
                wr64(rdN, m0Lo, m0Hi);
              } else if (funct3 === 1) {
                mulhS(alo, ahi, blo, bhi);
                wr64(rdN, m1Lo, m1Hi);
              } else if (funct3 === 2) {
                mulhSU(alo, ahi, blo, bhi);
                wr64(rdN, m1Lo, m1Hi);
              } else if (funct3 === 3) {
                mul128(alo, ahi, blo, bhi);
                wr64(rdN, m1Lo, m1Hi);
              } else if (funct3 === 4) {
                divS64(alo, ahi, blo, bhi);
                wr64(rdN, qLo, qHi);
              } else if (funct3 === 5) {
                divu64(alo, ahi, blo, bhi);
                wr64(rdN, qLo, qHi);
              } else if (funct3 === 6) {
                divS64(alo, ahi, blo, bhi);
                wr64(rdN, rLo, rHi);
              } else if (funct3 === 7) {
                divu64(alo, ahi, blo, bhi);
                wr64(rdN, rLo, rHi);
              } else {
                setFault(2);
              }
            } else {
              setFault(2);
            }
          } else if (opcode === 0x3b) {
            // OP-32: ADDW/SUBW/SLLW/SRLW/SRAW and M W-forms
            const alo = rlo(rs1);
            const blo = rlo(rs2);
            if (funct7 === 0) {
              if (funct3 === 0) {
                const v = (alo + blo) | 0;
                wr64(rdN, v, v < 0 ? -1 : 0);
              } else if (funct3 === 1) {
                const v = (alo << (blo & 31)) | 0;
                wr64(rdN, v, v < 0 ? -1 : 0);
              } else if (funct3 === 5) {
                const v = (alo >>> (blo & 31)) | 0;
                wr64(rdN, v, v < 0 ? -1 : 0);
              } else {
                setFault(2);
              }
            } else if (funct7 === 32) {
              if (funct3 === 0) {
                const v = (alo - blo) | 0;
                wr64(rdN, v, v < 0 ? -1 : 0);
              } else if (funct3 === 5) {
                const v = (alo >> (blo & 31)) | 0;
                wr64(rdN, v, v < 0 ? -1 : 0);
              } else {
                setFault(2);
              }
            } else if (funct7 === 1) {
              if (funct3 === 0) {
                const v = mul32Low(alo, blo);
                wr64(rdN, v, v < 0 ? -1 : 0);
              } else if (funct3 === 4) {
                const v = divS32(alo, blo);
                wr64(rdN, v, v < 0 ? -1 : 0);
              } else if (funct3 === 5) {
                const v = divU32(alo, blo) | 0;
                wr64(rdN, v, v < 0 ? -1 : 0);
              } else if (funct3 === 6) {
                const v = remS32(alo, blo);
                wr64(rdN, v, v < 0 ? -1 : 0);
              } else if (funct3 === 7) {
                const v = remU32(alo, blo) | 0;
                wr64(rdN, v, v < 0 ? -1 : 0);
              } else {
                setFault(2);
              }
            } else {
              setFault(2);
            }
          } else if (opcode === 0x2f) {
            // RV64A.  funct3=2 is W, funct3=3 is D.  Single hart, aq/rl ignored.
            if (funct3 !== 2 && funct3 !== 3) {
              setFault(2);
            } else {
              const funct5 = (insn >>> 27) & 31;
              const alo = rlo(rs1);
              const ahi = rhi(rs1);
              const srcLo = rlo(rs2);
              const srcHi = rhi(rs2);
              const dword = funct3 === 3 ? 1 : 0;
              let oldLo = 0;
              let oldHi = 0;
              let ok = 1;
              if (dword === 1) {
                if ((alo & 7) !== 0) {
                  setFault(funct5 === 2 ? 4 : 6);
                  ok = 0;
                } else if (ahi !== 0 || (alo >>> 0) > MEM_BYTES - 8) {
                  setFault(funct5 === 2 ? 5 : 7);
                  ok = 0;
                } else {
                  oldLo = listItem<number>("mem", "any", (alo >>> 2) + 1) | 0;
                  oldHi = listItem<number>("mem", "any", (alo >>> 2) + 2) | 0;
                }
              } else {
                if ((alo & 3) !== 0) {
                  setFault(funct5 === 2 ? 4 : 6);
                  ok = 0;
                } else if (ahi !== 0 || (alo >>> 0) > MEM_BYTES - 4) {
                  setFault(funct5 === 2 ? 5 : 7);
                  ok = 0;
                } else {
                  oldLo = listItem<number>("mem", "any", (alo >>> 2) + 1) | 0;
                  oldHi = oldLo < 0 ? -1 : 0;
                }
              }
              if (ok === 1) {
                if (funct5 === 2) {
                  // LR
                  resvValid = 1;
                  resvLo = alo;
                  resvHi = ahi;
                  wr64(rdN, oldLo, oldHi);
                } else if (funct5 === 3) {
                  // SC
                  if (resvValid !== 0 && resvLo === alo && resvHi === ahi) {
                    if (dword === 1) {
                      replaceListItem("mem", "any", (alo >>> 2) + 1, srcLo | 0);
                      replaceListItem("mem", "any", (alo >>> 2) + 2, srcHi | 0);
                    } else {
                      replaceListItem("mem", "any", (alo >>> 2) + 1, srcLo | 0);
                    }
                    wr64(rdN, 0, 0);
                  } else {
                    wr64(rdN, 1, 0);
                  }
                  resvValid = 0;
                } else {
                  // AMO
                  let nvLo = oldLo;
                  let nvHi = oldHi;
                  if (dword === 1) {
                    if (funct5 === 0) {
                      add64(oldLo, oldHi, srcLo, srcHi);
                      nvLo = outLo;
                      nvHi = outHi;
                    } else if (funct5 === 1) {
                      nvLo = srcLo;
                      nvHi = srcHi;
                    } else if (funct5 === 4) {
                      nvLo = (oldLo ^ srcLo) | 0;
                      nvHi = (oldHi ^ srcHi) | 0;
                    } else if (funct5 === 8) {
                      nvLo = (oldLo | srcLo) | 0;
                      nvHi = (oldHi | srcHi) | 0;
                    } else if (funct5 === 12) {
                      nvLo = (oldLo & srcLo) | 0;
                      nvHi = (oldHi & srcHi) | 0;
                    } else if (funct5 === 16) {
                      if (slt64(oldLo, oldHi, srcLo, srcHi) === 1) {
                        nvLo = oldLo;
                        nvHi = oldHi;
                      } else {
                        nvLo = srcLo;
                        nvHi = srcHi;
                      }
                    } else if (funct5 === 20) {
                      if (slt64(srcLo, srcHi, oldLo, oldHi) === 1) {
                        nvLo = oldLo;
                        nvHi = oldHi;
                      } else {
                        nvLo = srcLo;
                        nvHi = srcHi;
                      }
                    } else if (funct5 === 24) {
                      if (sltu64(oldLo, oldHi, srcLo, srcHi) === 1) {
                        nvLo = oldLo;
                        nvHi = oldHi;
                      } else {
                        nvLo = srcLo;
                        nvHi = srcHi;
                      }
                    } else if (funct5 === 28) {
                      if (sltu64(srcLo, srcHi, oldLo, oldHi) === 1) {
                        nvLo = oldLo;
                        nvHi = oldHi;
                      } else {
                        nvLo = srcLo;
                        nvHi = srcHi;
                      }
                    } else {
                      setFault(2);
                    }
                    if (faulted === 0) {
                      replaceListItem("mem", "any", (alo >>> 2) + 1, nvLo | 0);
                      replaceListItem("mem", "any", (alo >>> 2) + 2, nvHi | 0);
                      wr64(rdN, oldLo, oldHi);
                    }
                  } else {
                    if (funct5 === 0) {
                      nvLo = (oldLo + srcLo) | 0;
                    } else if (funct5 === 1) {
                      nvLo = srcLo;
                    } else if (funct5 === 4) {
                      nvLo = (oldLo ^ srcLo) | 0;
                    } else if (funct5 === 8) {
                      nvLo = (oldLo | srcLo) | 0;
                    } else if (funct5 === 12) {
                      nvLo = (oldLo & srcLo) | 0;
                    } else if (funct5 === 16) {
                      if ((oldLo | 0) < (srcLo | 0)) {
                        nvLo = oldLo;
                      } else {
                        nvLo = srcLo;
                      }
                    } else if (funct5 === 20) {
                      if ((oldLo | 0) > (srcLo | 0)) {
                        nvLo = oldLo;
                      } else {
                        nvLo = srcLo;
                      }
                    } else if (funct5 === 24) {
                      if ((oldLo >>> 0) < (srcLo >>> 0)) {
                        nvLo = oldLo;
                      } else {
                        nvLo = srcLo;
                      }
                    } else if (funct5 === 28) {
                      if ((oldLo >>> 0) > (srcLo >>> 0)) {
                        nvLo = oldLo;
                      } else {
                        nvLo = srcLo;
                      }
                    } else {
                      setFault(2);
                    }
                    if (faulted === 0) {
                      replaceListItem("mem", "any", (alo >>> 2) + 1, nvLo | 0);
                      wr64(rdN, oldLo, oldHi);
                    }
                  }
                  resvValid = 0;
                }
              }
            }
          } else if (opcode === 0x0f) {
            // FENCE / FENCE.I
          } else if (opcode === 0x73) {
            if (funct3 === 0) {
              if (insn === 115) {
                doSyscall();
              } else if (insn === 1048691) {
                setFault(3);
              } else {
                setFault(2);
              }
            } else if (funct3 === 1 || funct3 === 2 || funct3 === 3) {
              const csr = insn >>> 20;
              if (funct3 === 1) {
                writeCsr(csr, rlo(rs1));
              } else if (rs1 !== 0) {
                setFault(2);
              } else {
                const old = readCsr(csr);
                if (halted === 0 && rdN !== 0) {
                  wr64(rdN, old, old < 0 ? -1 : 0);
                }
              }
            } else if (funct3 === 5 || funct3 === 6 || funct3 === 7) {
              const csr = insn >>> 20;
              if (funct3 === 5) {
                writeCsr(csr, rs1);
              } else if (rs1 !== 0) {
                setFault(2);
              } else {
                const old = readCsr(csr);
                if (halted === 0 && rdN !== 0) {
                  wr64(rdN, old, old < 0 ? -1 : 0);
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
