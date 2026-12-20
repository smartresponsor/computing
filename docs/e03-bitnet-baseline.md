# E03 — BitNet baseline receipt (first E03 candidate)

Status: executed 2026-12-19 (America/Chicago) under owner GO
OD-2026-12-19-E03 (see `docs/owner-decisions.md`), which extends the
GO to package E03 for BitNet only as the first non-Rust baseline.
T-MAC, llama.cpp TQ1_0/PTQ1_0, oneDNN, and all other E-series
packages remain HOLD_OWNER_GO. This receipt qualifies one upstream
kernel family against the E01 oracle on one non-lab host. It is not
a lab-hardware result, not a model-quality result, and not a Rust
PASS claim (PAQ-12 remains deferred).

## Upstream pin

- Repository: `microsoft/BitNet` at the P02 pin
  `0b341e582afbf9e1011f24744b554c96a3477eb5` (2026-07-27), with its
  ggml/llama.cpp fork submodule `3rdparty/llama.cpp` at
  `390c307752ab78fd8189f359d6954c9ba1be74af`. No BitNet code was
  copied into this repository; the harness links the built
  `libggml-cpu` from a local checkout.
- License: MIT (Microsoft). Model weights have separate terms and
  were not downloaded; this qualification is kernel-level only.
- Kernel family qualified: native I2_S GEMV/GEMM in the ggml fork
  (`ggml/src/ggml-cpu/ggml-cpu-i2s.c`, vec_dot in
  `ggml/src/ggml-cpu/quants.c`, caller dispatch in
  `ggml/src/ggml-cpu/ggml-cpu.c`). The TL1 (ARM) / TL2 (x86 LUT)
  paths are compile-time options (`BITNET_ARM_TL1`,
  `BITNET_X86_TL2`, both OFF by default) and were not qualified;
  neither was the interleaved-repack variant or the llamafile sgemm
  path that also exists in the fork.
- Form factor: a full inference framework (bitnet.cpp + llama.cpp
  fork), not a small embeddable kernel library. The I2_S kernels are
  nevertheless reachable as exported symbols
  (`ggml_gemv_i2_i8_s`, `ggml_gemm_i2_i8_s`) without a model, which
  is what made kernel-level qualification possible.

## Environment and build

- Host: cloud VM, AMD EPYC 9D25, 4 vCPUs, Linux x86_64; flags
  include AVX2, AVX512F/BW/VL, AVX512VBMI/VBMI2, AVX512VNNI,
  AVX_VNNI. Not lab hardware.
- Toolchain: gcc 13.3.0, cmake 3.28.3, Release build of the `ggml`
  target only (no tests/examples/server/tools, OpenMP off). Two
  builds of the same pin:
  - **AVX2-only build** (`GGML_NATIVE=OFF`, AVX2 on, AVX512/VNNI
    off): a lab-ISA proxy — this is the instruction set the Gold
    6130 and E5-2680 v4 can execute for this kernel family.
  - **Native build** (`GGML_NATIVE=ON`, `-march=native`): enables
    the compile-time VNNI branch (`__AVXVNNI__` /
    `__AVX512VNNI__+VL`) in the GEMM kernel.
- Dispatch is compile-time, not runtime: the same source produces
  an AVX2 `maddubs` kernel or a VNNI `dpbusd` kernel depending on
  build flags. A binary built native would not run its GEMM path
  selection on lab CPUs; a binary built AVX2 runs everywhere here.
  There is no AVX512-without-VNNI kernel variant in this family:
  AVX512F appears only in block-size guards.

## Semantics established before comparison

- Encoding: I2_S, 2 bits per weight, codes 0/1/2 map to ternary
  -1/0/+1 (code 3 unused by the quantizer; dequantizer maps it to
  0). One f32 weight scale is stored after the packed tensor
  (whole-tensor scale, not group scales); activations are int8
  with a per-column scale and sum (`quantize_row_i8_s`).
- Layout: planar within 128-element blocks — byte `gp` of a block
  holds k = gp, 32+gp, 64+gp, 96+gp. Not byte-compatible with
  E01 base-3, Quintrit velurex, or ggml TQ1_0; transcoding needed
  between any pair.
- Kernel contract: the kernel computes `sum(code * x)` into f32;
  the caller subtracts the per-column activation sum and applies
  `weight_scale / act_scale`. With unit scales the exact integer
  result is `kernel_out - act_sum`, which is what the harness
  compares against the i64 oracle.
- Shape contract: K must be a multiple of 128 (`nb = n / 128`,
  tails are not handled by these kernels); M and B are arbitrary
  (GEMM processes 4x4 tiles with remainder paths, GEMV blocks of
  16 rows with a remainder path — both verified below, including
  M=1, 18, 20 with sentinel checks for out-of-bounds writes).
- Accumulation: i32 accumulators; the AVX2 `maddubs` i16 lanes
  cannot saturate for codes in {0,1,2} and full-range int8
  (worst lane sum bounded by construction), and the f32 output
  holds the exact integer while |result| < 2^24, the same bound
  class as Quintrit. K=16384 exactness verified below.

## Exactness vs E01 oracle

Harness: `qualification/e03-bitnet/main.c` (standalone artifact,
not part of the library crate). Same deterministic inputs to both
sides, caller pattern replicated (GEMM in 4-column chunks, GEMV
for remainder columns), elementwise exact comparison after the
activation-sum subtraction. Both builds (AVX2-only and native)
passed every case with zero mismatches and zero sentinel
overwrites:

| Case | B | M | K |
|---|---|---|---|
| random, 33% zero weights | 1 | 64 | 128 |
| random, 33% zero | 1 | 128 | 640 |
| random, 90% zero | 1 | 64 | 3072 |
| random, 33% zero | 4 | 64 | 640 |
| random, 50% zero | 16 | 128 | 1024 |
| random, B=3 / B=5 remainders | 3, 5 | 64 | 1024 |
| M=20 (not mult. 16), M=18, M=1 | 1, 4, 1 | 20, 18, 1 | 640, 640, 128 |
| x=-128 w=+1; x=127 w=+1 | 2 | 64 | 640 |
| alternating extremes; all zero weights | 2 | 64 | 640 |
| large K | 1 | 64 | 16384 |

Explicitly separated incompatible / unqualified cases:

- K not a multiple of 128: not handled by the I2_S kernels
  (truncated block count); caller must pad. Quintrit handles
  arbitrary K; E01 oracle handles arbitrary K.
- Group scales, pentary weights: not present. Whole-tensor weight
  scale + per-column activation scale only.
- TL2 LUT path, interleaved repack path, llamafile sgemm path,
  GPU kernels, model-level inference: not qualified here.
- Upstream test suite: not run (kernel-level harness against the
  independent oracle was the acceptance path for this receipt;
  `test-quantize-fns` etc. exist upstream for a later session).

## The batched-without-VNNI question

Yes. Unlike Quintrit, whose only vectorized batch path requires
VBMI+VNNI, BitNet's I2_S GEMM is a true 4-row x 4-column tiled
AVX2 kernel (`maddubs` + `madd`) that runs on any AVX2 CPU, with
VNNI as a compile-time acceleration of the same kernel, not a
requirement. On the lab Gold 6130 and E5-2680 v4 the AVX2 GEMM
and GEMV paths are exactly the paths measured in the AVX2-only
build below (same ISA; lab clock/memory behavior unmeasured).
The AVX512 units of the Gold remain unused by this kernel family.

## Raw metrics (this VM only, single thread)

Median of 21 reps (7 for B=16), warmup excluded, kernel only
(pack/transcode and the per-column sum subtraction excluded;
subtraction is one pass over B*M f32). Dense-equivalent GOPS =
2*B*M*K / time per `docs/qualification.md`; not hardware GOPS.
Quintrit columns are the E02 receipt numbers on the same VM and
shapes, repeated for same-host context; semantics differ
(I2_S 2 bits/weight planar vs velurex 5 trits/byte, K multiple
of 128 vs arbitrary K, LUT build included in Quintrit GEMV).

| Shape | BitNet AVX2-only | BitNet native (VNNI) | Quintrit AVX2 wide (E02) | Quintrit best (E02) |
|---|---|---|---|---|
| B=1 M=1024 K=1024 | 0.024 ms (87.8) | 0.027 ms (79.0) | 0.038 ms (54.9) | 0.011 ms AVX-512 (195.0) |
| B=1 M=4096 K=4096 | 0.310 ms (108.3) | 0.379 ms (88.5) | 0.600 ms (55.9) | 0.159 ms AVX-512 (211.2) |
| B=16 M=4096 K=4096 | 3.917 ms (137.1) | 2.434 ms (220.5) | 9.465 ms repeat (56.7) | 1.563 ms batch VNNI (343.5) |

A repeat run reproduced the AVX2 medians within ~3%
(0.300 ms / 3.909 ms) and native within ~2%.

Reading, narrowly and only for this VM: at lab-reachable ISA
(AVX2), the BitNet I2_S kernels are roughly 1.9x the Quintrit
AVX2 GEMV at B=1 and roughly 2.4x the Quintrit per-token repeat
at B=16, because BitNet has a real batched GEMM and a denser
inner loop for this format. On a VBMI/VNNI host Quintrit's
AVX-512/VNNI paths are faster than both BitNet builds. No
conclusion for lab hardware is licensed until these kernels run
on the Gold 6130 / E5-2680 v4 hosts; AVX2 code speed does not
transfer across microarchitectures by ISA name alone.

## Verdict

BitNet I2_S **qualifies as the E03 gold baseline** for ternary
W2A8 on lab-reachable ISA: exact against the E01 oracle on every
compatible case in both builds, true batched GEMM without VNNI,
arbitrary M/B, MIT license. Its costs as a baseline/adoption
source: framework form factor, compile-time ISA dispatch,
K multiple of 128, whole-tensor scale only, 2 bits/weight
(25% larger than 5-trit packing by pure packing: 2 vs
1.6 bits/weight; real memory must be measured together with
metadata — scales, alignment, and auxiliary structures), f32
output bound, and a fork
of llama.cpp whose divergence from upstream ggml is itself a
maintenance surface (P03 territory).

Implication for adopt/extend/build: the E02 gap statement needs
one correction — batched GEMM without VNNI is not unserved; it
is served by BitNet's AVX2 kernel at the numbers above. A
Computing build case must now beat or complement that baseline
on lab hardware (e.g. AVX512F/BW without VBMI, 5-trit density
with a batched AVX2 kernel, adaptive sparse, pentary), not
merely exist. Whether it can is a lab-measurement question.

Remaining E03 scope: T-MAC, llama.cpp TQ1_0/PTQ1_0, oneDNN s8
denominator, TL2 path, and all lab-host runs — each still
HOLD_OWNER_GO beyond this BitNet-only extension.

## Subsequent integration correction (2026-12-20)

The original results above remain historical measurements of their
tested inputs. The second-backend integration expanded the test matrix
to include K=16,384 at full negative activation extremum and all +1
weights. Untiled AVX2 GEMV returned +2,097,152 instead of -2,097,152,
due to 16-bit accumulation across blocks before widening. The Computing
worker fences calls to at most 15 blocks (1920 K) and reduces corrected
partials in i64. The regression now passes. Do not treat the previous
random large-K result as full-range qualification, and do not compare
historical untiled numbers against a newly corrected implementation
without disclosing the differing exactness and timing contracts.
See [the integration receipt](../prototype/bitnet/README.md).
