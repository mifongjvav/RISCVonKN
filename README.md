# RISCVonKN

用 **NekoC** 的 TypeScript 子集写的 **RV32IMAC / RV64IMAC 用户态 RISC-V 机器码解释器**。源码编译成 `.bcmkn`，由 NekoC 的原生引擎 / Kitten N 运行时执行。

已经能运行 **带完整标准库的 Go `fmt` 程序**：

```text
hello from Go on Kitten N
sum 45
```

这是真正的 Go 1.27 `linux/riscv64` 静态 ELF，由 Go 编译器生成，不是手写汇编，也不是只调用 `write` 的 leaf。Go runtime 的 512 MB 堆预留被映射成 **稀疏虚拟地址**，只有实际访问到的 4 KiB 页才分配 Kitten 列表项。

当前包含三个目标：

- **RV32IMAC**（`src/main.ts`，ELF32，128 KiB 平坦内存，33/33 回归）
- **RV64IMAC**（`src/rv64.ts`，raw image，128 KiB 平坦测试核心，17/17 回归）
- **RV64IMAC + F/D 子集 + 稀疏内存**（`src/rv64vm.ts`，运行标准 Go 的变体）

两者测试核心都不在运行时解析 ELF；测试镜像在构建期注入 Kitten N 的“列表”。Go runtime 变体使用 2 MiB 低端平坦内存放 ELF/stack，2 MiB–2 GiB 走按需分页。

---

## 快速开始（Windows）

```powershell
# 运行 RV32 示例：输出 sum=5050，并与独立的 Go 参考模拟器对比
python tools/run_case.py examples/hello.S --compare --ticks 10

# 运行 RV64 示例（同一个程序的 RV64 版本）
python tools/run_case64.py examples64/hello.S --compare --ticks 10

# 跑全部 RV32 回归
python tools/run_tests.py

# 跑全部 RV64 回归
python tools/run_tests64.py

# 随机差分测试
python tools/fuzz.py --count 24 --n 150
python tools/fuzz64.py --count 18 --n 160
```

## Go 程序（runtime-free leaf）

`go/leaf` 是一个真正的 `package main` Go 程序，但用自定义 `_start` 绕过 Go runtime：Go 负责 `Fib`/`Format`/`main` 的机器码，汇编只做 `write`/`exit`。

```powershell
python tools\build_go_leaf.py
.\tools\nekoc\nekoc.exe run dist\riscvonkn-go-leaf.bcmkn --ticks 10 --out go-leaf.json
```

输出：

```text
6765
```

它使用 2 MiB 平坦内存（Go ELF 的 code/data/BSS），不是 512 MB 的虚拟堆。源码和构建脚本在 `go/leaf/`、`tools/build_go_leaf.py`。

## 标准 Go runtime + `fmt`

`go/vm` 是一个普通的 Go 程序：

```go
package main

import "fmt"

func main() {
	sum := 0
	xs := make([]int, 10)
	for i := range xs {
		xs[i] = i
		sum += xs[i]
	}
	fmt.Println("hello from Go on Kitten N")
	fmt.Println("sum", sum)
}
```

构建并运行：

```powershell
python tools\build_go_vm.py
.\tools\nekoc\nekoc.exe run dist\riscvonkn-go-runtime.bcmkn --ticks 9000 --out go-vm.json

# 或者一条命令
python tools\run_go_vm.py
```

输出（`go-vm.json` 的 `logs`）：

```text
hello from Go on Kitten N
sum 45
```

实测约 **339,842 条 guest 指令**、9000 ticks（约 90 秒，Windows + NekoC 0.5.0 原生 CLI）。`result` 为 `exit=0, error=0`。

预编译的 `.bcmkn`（RV32/RV64/Go leaf/标准 Go）放在 [GitHub Releases](https://github.com/mifongjvav/RISCVonKN/releases)；仓库本身只提交源码，不提交 `dist/`。

内存布局：

| 区域 | 地址 |
|---|---|
| 低端平坦内存 | `0x000000`–`0x1FFFFF`（2 MiB，Go ELF + 初始栈） |
| 初始栈 | 栈顶 `0x200000`，`sp=0x1FF000` |
| 稀疏页表 | `0x200000`–`0x7FFFFFFF`，4 KiB/页，2 MiB–2 GiB |
| 物理页池 | 初始 16 页，访问新页时追加 |
| `mmap` | 只返回虚拟地址；首次读写才分配物理页 |

Go 的 `sysReserve`/`sysMap` 会预留 512 MB 堆、约 258 MB arena 元数据以及 scavenge index；这些区间只占页表项，不占 `mem`/`phys` 的物理页。当前 `.bcmkn` 约 25 MB，低于 NekoC 的 4,000,000 结构 token 限制。

### 这个 Go 方案的边界

为了在单 hart、纯积木解释器里跑通，`tools/build_go_vm.py` 做了两个明确的 shim：

1. `mmap` 的 `MAP_FIXED` 只保证返回请求地址；不检查重叠，`munmap`/`mprotect` 是 no-op，页面不会回收。
2. `runtime.gcenable` 的入口被改写为 `ret`。真实 `gcenable` 会等待 sweep/scavenge 后台 goroutine，而 `clone` 目前返回一个假 tid、没有第二个 OS 线程；`GOGC=off` 让这些 worker 对 demo 不必要。`clone`、`futex`、`rt_sigaction`、`sigaltstack` 仍然是单 hart no-op。

因此当前可以运行**不主动创建 goroutine、不依赖 GC/信号/文件系统**的 Go 程序；`fmt`、切片、字符串、整数/浮点格式化以及普通堆分配可用。`go func()`、`sync` 等待、网络、`os.Open`、GC 压力测试仍会失败或卡住。要支持它们，需要真正的 guest 线程调度或协作式 `clone`，这是下一步。

## 从机器码生成 `.bcmkn`

```powershell
# raw RV32（默认加载到 0x10000，入口也是 0x10000）
python tools/make_bcmkn.py program.bin -o program.bcmkn

# raw RV64
python tools/make_bcmkn.py program.bin --rv64 --base 0x10000 -o program.bcmkn

# ELF32 / ELF64（自动判断位数，读取 PT_LOAD 和 e_entry）
python tools/make_bcmkn.py program.elf -o program.bcmkn
```

常用参数：`--entry`、`--base`、`--max-steps`、`--stack-top`、`--input`、`--no-build`。
`make_bcmkn.py` 生成的测试型 IMAC 解释器内存固定 128 KiB；超过会直接报错。标准 Go 走单独的 `src/rv64vm.ts` + `tools/build_go_vm.py` 管线（2 MiB 低端 + 稀疏高端），不经过这里的 128 KiB 限制。

生成的 `.bcmkn` 内置 `sum=5050` 示例之外的解释器本体，运行时通过 `outText` 监视器/`say` 和 `result` 列表展示结果。

长程序未跑完时，同时提高 `--max-steps` 和 `--ticks`；`--ticks` 是 NekoC 帧数，每帧约 200 万字节码预算。

示例输出：

```text
sum=5050
--- result ---
exit      0
steps     358
error     0
pc        0x0001009c
...
--- compare: ok ---
```

NekoC 0.5.0 原生 CLI（Windows x64）放在 `tools/nekoc/`。如果换平台，从
[NekoC Releases](https://github.com/NekoX-Lab/NekoC/releases) 下载对应包，解压后把
`nekoc`（Linux/macOS）或 `nekoc.exe` 和 `frontend/` 放到 `tools/nekoc/`，或设置
`NEKOC` 环境变量指向可执行文件。

## 它现在能做什么

- **RV32I 全部整数指令**：LUI/AUIPC/JAL/JALR/分支/加载/存储/OP-IMM/OP/FENCE/SYSTEM。
- **RV32M**：MUL/MULH/MULHSU/MULHU/DIV/DIVU/REM/REMU。
- **RV32A**：LR.W / SC.W / AMOADD/SWAP/XOR/AND/OR/MIN/MAX/MINU/MAXU.W；单 hart 原子语义，保留地址按普通存储/AMO 失效。
- **RV32C**：整数压缩指令子集（C.ADDI/LI/LUI/ADDI16SP/ADDI4SPN、C.SLLI/SRLI/SRAI/ANDI、C.SUB/XOR/OR/AND、C.MV/ADD、C.LW/SW/LWSP/SWSP、C.J/C.JAL/C.JR/C.JALR/C.BEQZ/C.BNEZ、C.NOP/EBREAK）。压缩指令在运行时展开成规范 32 位指令，PC 仍按 2 字节递增。
- **RV64I/M/A/C**：64 位寄存器用 hi/lo 对存放在 Kitten 列表中；支持 LD/SD/LWU、ADDIW/SLLIW/SRLIW/SRAIW、ADDW/SUBW/SLLW/SRLW/SRAW、MULW/DIVW/DIVUW/REMW/REMUW、64 位 MUL/DIV/REM、LR.D/SC.D/AMO*.D 与 .W 变体，以及 RV64 压缩指令（C.ADDIW、C.SUBW/ADDW、C.LD/SD/LDSP/SDSP、C.SLLI/SRLI/SRAI 6 位 shamt 等）。
- **Zicsr 读侧（RV32/RV64）**：用户态可读 `cycle`/`time`/`instret`（以退休指令数作为确定性时钟），写只读 CSR 按非法指令陷入。
- 测试核心 128 KiB 字节寻址内存；Go runtime 变体是 2 MiB 低端平坦内存 + 2 MiB–2 GiB 稀疏页。小端；字/半字/字节加载存储；非对齐和越界访问按 RISC-V cause 陷入。
- 最小 Linux/RISC-V 用户态 `ecall`（RV32/RV64 都支持；Go 变体额外支持 `fcntl`、`sched_getaffinity`、非零 `clock_gettime` 等）：
  - `write(64)` / `read(63)`；stdin 由 `tests/<case>.in` 注入，`read` 顺序消费
  - `exit(93)` / `exit_group(94)`、`brk(214)`
  - `mmap(222)`（匿名、固定堆区，最多到栈前 4 KiB）、`munmap(215)`、`mprotect(226)`、`madvise(233)`
  - `openat(56)` 返回 `-ENOENT`、`close(57)`、`gettimeofday(169)`、`clock_gettime(113)`（确定性零时间）
  - `uname(160)`、`getrandom(278)`（零填充）、`futex(98)`/`prctl(167)`/信号相关调用（单 hart no-op）
  - `getpid(172)`、`gettid(178)`、`sched_yield(124)`、`sched_getaffinity(123)`
  - 未知系统调用返回 `-ENOSYS`
- 陷入码：0 指令地址非对齐、1 取指越界、2 非法指令、3 EBREAK、4 加载非对齐、5 加载越界、6 存储非对齐、7 存储越界、99 指令预算耗尽。
- 输出同时写入可比较的 `outBytes` 列表和 ASCII 日志；测试不依赖日志截断。

## 目录

```text
src/main.ts           RV32IMAC 解释器（CPU 主循环内联）
src/rv64.ts           RV64IMAC 测试解释器（64 位 hi/lo 对）
src/rv64vm.ts         RV64IMAC + F/D 子集 + 稀疏页（标准 Go 变体）
tools/rvasm.py        RV32IMAC / RV64IMAC 汇编器（--rv64 输出 raw image）
tools/mkcase.py       RV32：把 ELF32 PT_LOAD 注入 .bcmkn
tools/mkcase64.py     RV64：把 raw image 注入 .bcmkn
tools/run_tests.py    RV32 差分回归
tools/run_tests64.py  RV64 差分回归
tools/run_case.py     运行单个 RV32 程序并打印结果
tools/run_case64.py   运行单个 RV64 程序并打印结果
tools/make_bcmkn.py   机器码/ELF → 可导入的 .bcmkn
go/leaf/              runtime-free Go 程序（Fib/Format/main）
go/vm/                标准 Go + fmt demo（切片、堆分配、字符串输出）
tools/build_go_leaf.py 编译 Go leaf，生成 2 MiB RV64 .bcmkn
tools/build_go_vm.py   编译标准 Go ELF64 + 初始栈，生成稀疏内存 .bcmkn
tools/run_go_vm.py     构建并运行标准 Go demo，打印日志和 result
tools/fuzz.py         RV32 随机差分
tools/fuzz64.py       RV64 随机差分
ref/ref.go            RV32IMAC Go oracle
ref64/ref64.go        RV64IMAC Go oracle
tests/*.S             RV32 手写汇编回归
tests64/*.S           RV64 手写汇编回归
examples/ examples64/ RV32/RV64 示例
tools/nekoc/          NekoC 0.5.0 原生 CLI（Windows x64）
build/ build64/       生成物（解释器、镜像、case、快照）
```

## 内存与初始状态（测试核心）

| 区域 | 地址 |
|---|---|
| 内存总量 | `0x00000000` – `0x0001FFFF`（128 KiB，RV32/RV64 测试核心相同） |
| 测试镜像 | `0x00010000` 起（RV32 ELF32 / RV64 raw image） |
| 初始栈顶 | `0x00020000`，`sp = 0x1FFF0` |
| 初始 PC | ELF `e_entry`（通常是 `_start`） |
| 堆起点 | 镜像末尾向上 16 字节对齐 |

内存镜像以 32768 个 32 位字存放在项目列表 `mem` 中。`config` 列表为
`[entry, maxSteps, stackTop, heapBase]`，由 `tools/mkcase.py` 在编译后注入，因此运行时不需要 ELF 解析或 2 MB 的十六进制字符串解码。

Go runtime 变体的 `config` 扩展为
`[entry, maxSteps, stackTop, heapBase, paged, physNext, vaNext]`；`paged=1` 启用稀疏页，`physNext` 是已分配物理页数，`vaNext` 是下一个空闲虚拟地址。

## 构建解释器

```powershell
.\tools\nekoc\nekoc.exe check src\main.ts
.\tools\nekoc\nekoc.exe build src\main.ts -o build\interpreter.bcmkn
.\tools\nekoc\nekoc.exe validate build\interpreter.bcmkn

.\tools\nekoc\nekoc.exe check src\rv64.ts
.\tools\nekoc\nekoc.exe build src\rv64.ts -o build64\interpreter64.bcmkn
.\tools\nekoc\nekoc.exe validate build64\interpreter64.bcmkn
```

`run_tests.py` 会在源码更新后自动重建。每个测试 case 是解释器 `.bcmkn` 的副本，只替换 `mem`/`config`/`regs`/`result`/`outBytes` 列表。

## 运行机制和 NekoC 限制

这些是实现时踩到的、会直接影响设计的点：

1. **Kitten N 数组不能按动态下标写**。NekoC 对 `mem[addr] = x` 有编译期限制，所以内存和寄存器改用项目“列表”积木，通过 `listItem` / `replaceListItem` 访问。
2. **普通循环默认每帧只走一轮**。CPU 主循环必须包在 `warp` 里；引擎每帧约 200 万字节码后让出，下一 tick 自动续跑。
3. **每条指令调用一次函数会分配调用帧**。`step()` 作为独立函数执行时，1.5 万条指令约 7 秒；把解码/执行内联进 `onStart` 的循环后降到约 1.5–2 秒。
4. **通用 `& | ^` 的代价高**。NekoC 把寄存器间的位运算降成最多 32 次循环的 warp 自制积木。热路径尽量用移位、加减和低位掩码；`lui`、`jalr`、S 型立即数和字节/半字存储都改成了无通用位运算的写法。
5. **动态 `String.fromCharCode` 不支持**。输出用 95 字符 ASCII 查表拼日志，同时把原始字节追加到 `outBytes` 供测试精确比较。
6. **RISC-V C 的 IALIGN=16**。32 位指令可以出现在 2 字节边界；解释器已按此实现，汇编器仍会倾向把普通 32 位指令对齐到 4 字节。压缩分支/跳转的链接地址按 PC+2 处理。
7. **stdin 不是文件系统**。测试用例旁的 `tests/<case>.in` 会被 `mkcase.py` 注入 `stdin` 列表，`read(0)` 顺序消费；`openat` 仍返回 `-ENOENT`。
8. **RV64 常量/镜像**。`rvasm.py --rv64` 的 `li` 只接受 signed 32 位；任意 64 位常量用 `.dword` + `ld`。测试核心仍是 raw image + `mkcase64.py`；标准 Go 变体在构建期解析 ELF64 并注入 `mem`。
9. **RV64 寄存器是 hi/lo 对**。每条 64 位算术跨两个 Kitten 列表项，速度比 RV32 慢；测试核心默认 128 KiB 平坦内存，Go leaf 使用生成出的 2 MiB 平坦变体，标准 Go 使用 2 MiB 平坦 + 稀疏高端。

## 性能（本机实测）

NekoC 0.5.0 原生 CLI、默认 JIT、Windows（RV32/RV64 测试核心 128 KiB；RV64 Go 2 MiB 低端 + 稀疏高端）：

- 15,000 条 `addi` 直线程序：约 1.1 s（含约 0.2 s 载入/编译）。
- 15,000 条 `lw`：约 1.4 s。
- 5,000 次 `addi + addi + bne` 循环（15,006 条）：约 1.5–2.1 s。
- 5,000 次 `c.addi + c.addi + c.bnez` 循环（15,007 条）：约 2.7–4.0 s。
- RV64：5,000 次 `addi + addi + bne`（15,006 条）约 6 s。
- 标准 Go `fmt` demo：**339,842 条指令 / 9000 ticks / 约 90 秒**（Windows + NekoC 0.5.0 原生 CLI，含加载 25 MB 作品）。
- 吞吐大致 **RV32 8k–20k 条/秒，RV64 约 2.5k–5k 条/秒**，取决于指令组合、列表访问和稀疏页命中率。
- 每次 `nekoc run` 的固定开销约 0.2–0.8 s（小型测试作品）；25 MB Go 作品首次载入明显更久。

压缩指令循环约 5k 条/秒，32 位指令循环约 8k 条/秒；runtime-free Go leaf 271 条指令，标准 Go `fmt` 约 34 万条指令。当前已能跑通单线程 Go 程序，但 goroutine/GC worker/信号仍受单 hart shim 限制。后续要做真正的 guest 线程调度，并继续优化：两级页表、AOT 翻译、减少列表访问或原生扩展。

## 测试与验证

- `tests/` 覆盖 R/I/M/A/C 指令、分支、跳转、load/store、CSR、ecall、stdin 和各类陷入。
- `ref/ref.go` 是独立实现，使用 Go 标准库 `debug/elf` 读取同一个 ELF，执行同一套 syscall 语义；`run_tests.py` 对比：
  - 输出字节
  - exit code
  - trap / faulted / fault PC
  - 最终 PC、退休指令数
  - 全部 32 个寄存器
- `tools/fuzz.py` 随机生成直线 ALU、load/store、结构化分支和 JAL/JALR 程序，做同样的差分。
- RV32 回归：**33/33**；随机差分累计 **150+ 例**通过（ALU/内存/分支/跳转/A/C）。
- RV64 回归：**17/17**；随机差分累计 **80+ 例**通过（ALU/内存/分支/C/AMO，`fuzz64.py`）。
- Go leaf：`go build` 的 ELF64 在 RV64 解释器上输出 `6765`，271 条指令，2 MiB 内存。
- 标准 Go runtime：`fmt.Println` + `make([]int, 10)` demo 输出 `hello from Go on Kitten N` / `sum 45`，exit 0；无非法指令/访存 fault。

## 路线图

1. **RV32IMAC（已完成）**：用户态、汇编工具链、差分测试。
2. **RV64IMAC（第一版完成）**：64 位寄存器/算术、A/C、raw image、独立 oracle、Linux 用户态 syscall/Zicsr；已跑通 runtime-free Go leaf。
3. **标准 Go runtime（单线程版已完成）**：稀疏页、mmap、初始 auxv 栈、F/D 软浮点、`fmt`/切片/堆分配；`runtime.gcenable` 单 hart shim。
4. **Go 线程与 GC**：实现协作式 guest 线程/`clone`（父子共享地址空间、独立寄存器与栈）、futex 等待队列、信号/TLS；去掉 `gcenable` patch，恢复后台 sweep/scavenge。
5. **更多 RV32 用户态兼容**：文件系统、线程、更大的 `mmap`/内存。
6. **运行时 ELF 加载**：目前是构建期注入；下一步实现 ELF32/ELF64 解析和按页映射，才能直接喂任意静态 Linux ELF。
7. **Linux 内核**：需要 SBI、虚拟内存、设备、中断等完整系统模式；长期目标，不是当前阶段。

## 备注

- 解释器只实现了 RV32IMAC / RV64IMAC + 最小 Zicsr（RV32/RV64）；Go 变体额外有 F/D 子集软浮点。不是完整 RISC-V 认证实现；RV64 尚无运行时 ELF64 装载器、guest 线程和真信号；未测试的语义以 `ref/ref.go` 和汇编回归为准。
- 测试 ELF 是标准 ELF32 little-endian RISC-V，可作为真实 Linux/RISC-V 程序的基础；但当前只实现了很小的 syscall 子集。
- NekoC 是 MIT 许可；本项目的 NekoC 二进制和前端来自 NekoC 0.5.0 官方 Release。
