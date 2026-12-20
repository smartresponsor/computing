# P02 — Competitive inventory

Status: drafted 2026-12-19 (America/Chicago). Package P02, milestone M0,
task RUST-3, authorization `planning_only`. This document is research
evidence for the adopt / extend / build / stop decision. It is not a
benchmark, not a performance claim, and not authorization for E02/E03.
No candidate was cloned, built, or run for this inventory. Performance
numbers quoted from upstream READMEs are upstream claims, not Computing
measurements, and are not reproduced as results here.

## Question and yardstick

Computing's first milestone is exact `Y = X[B,K] * W[M,K]^T` (GEMV at
B=1, GEMM at B>1) with INT8 activations, ternary `{-1,0,1}` or pentary
`{-2,-1,0,1,2}` weights, group scales, and an i64 oracle (E01, merged
in PR #1, merge commit `3e081e0e45792a84f971f0dac1136d49ade3531e`).
Target CPUs are commodity and older server parts: the lab candidates
are dual E5-2680 v4 (AVX2) and dual Xeon Gold 6130 (AVX512F/BW, no
VNNI, no VBMI, no AMX assumed). A candidate is useful here only insofar
as it (a) covers ternary INT8 GEMV/GEMM exactly or near-exactly,
(b) runs its fast path on AVX2 and/or AVX512F/BW without VNNI/VBMI,
(c) exposes a library/kernel API rather than only a full runtime, and
(d) is licensed and maintained well enough to adopt or contribute to.
Pentary support is scored separately: no candidate below documents
five-level `{-2..2}` weights, so pentary remains an unserved niche in
this inventory, not a reason by itself to build.

## Method

Pins are the default-branch HEAD of each official GitHub repository as
read on 2026-12-19 via the GitHub connector, sequentially. Evidence is
the repository's own README, license files, Cargo manifests, and the
specific docs named per candidate, read at the pin. Repository
metadata (stars, open issues, pushed-at) is a maturity signal only.
Code search was used as a locator; claims below rest on files read at
the pin. Anything not established from those sources is marked
unknown/unverified. Transitive dependency licenses, model/checkpoint
terms, and release artifacts were not audited; that is P03.

## Comparison matrix

| Candidate | Pin (default branch HEAD, 2026-12-19) | License (repo files) | Language / form | Ternary INT8 GEMV/GEMM | ISA fast path vs target CPUs | Activity at pin | Verdict for E02/E03 |
|---|---|---|---|---|---|---|---|
| Quintrit (`velurex-labs/quintrit`) | `7069d80c91de34178204a7baf1ee915bff62ef1c` (2026-12-17) | Apache-2.0 + NOTICE | Rust crates + C/Python/CLI/server | Yes: exact integer ternary x int8, 5 trits/byte, GEMV and batched GEMV | AVX2 kernel fits both lab CPUs; AVX-512 kernel needs BW+VBMI, so Gold 6130 falls back to AVX2; batched prefill fast path needs VNNI | Created 2026-11-10, 0 stars, 0 open issues; very young, single maintainer named | **E02 first**: closest Rust kernel candidate; qualify exactness and AVX2 fallback |
| Candle (`huggingface/candle`) | `e3e84bdddd7166561f862054a54a82fa49bde1b8` (2026-12-12) | MIT OR Apache-2.0 (Cargo.toml, both license files) | Rust ML framework, library | Quantized GGUF/GGML types; TQ1_0 found only in Metal kernels at pin, CPU ternary unverified | Optimized CPU backend, optional MKL; CUDA/Metal; exact x86 ISA dispatch unverified | 21,575 stars, pushed 2026-12-17, version 0.11.1 | **E02 second**: integration/custom-op host, not a ternary kernel source until CPU TQ path is proven |
| tract (`sonos/tract`) | `c120f04854c60ea282a9a8f48008011e276e1487` (2026-12-18) | MIT OR Apache-2.0 (LICENSE) | Rust ONNX/NNEF runtime, library + CLI + C API | No ternary documented; block-quant Q4_0 W4A8 GEMV and int8 quantized kernels exist | Hand-rolled SIMD micro-kernels x86/ARM/SVE; Metal/CUDA optional; AVX2/AVX512 specifics unverified | 3,164 stars, pushed 2026-12-19, MSRV 1.91 | E02 only as runtime-integration reference; not a low-bit kernel candidate |
| mistral.rs (`EricLBuehler/mistral.rs`) | `3de766de0d2742f8362eef532d76f2be354bf9aa` (2026-12-04) | MIT | Rust LLM runtime, CLI/server/SDKs | GGUF 2–8 bit, ISQ/GPTQ/AWQ/HQQ/FP8; TQ1_0/TQ2_0 appear as GGUF type ids, execution path unverified | CPU images exist; emphasis CUDA/Metal/paged attention; x86 ISA requirements unverified | 7,954 stars, pushed 2026-12-04, workspace version 0.10.0, MSRV 1.95 | Defer: full runtime duplicates non-goals; revisit only as consumer/integration target |
| BitNet-rs (`EffortlessMetrics/BitNet-rs`) | `5834852fdb0ffb8f41ab85edbc25e232c104bcf9` (2026-10-31) | **Inconsistent**: LICENSE is MIT (Microsoft copyright), README badge says MIT OR Apache-2.0, GitHub metadata MIT | Rust GGUF runtime, ~200 crates, CLI | I2_S/TL1/TL2 quantization and scalar/AVX2/AVX-512 kernels, diagnostic only | AVX2 and AVX-512 diagnostics with receipts; VBMI/VNNI requirements unverified | 7 stars, 82 open issues, pushed 2026-11-20, explicitly pre-alpha | Do not adopt; architecture/receipt reference only until license and coherent-output gates clear |
| BitNet (`microsoft/BitNet`) | `0b341e582afbf9e1011f24744b554c96a3477eb5` (2026-07-27) | MIT | C++ inference framework (bitnet.cpp) + GPU kernels | Yes: I2_S/TL1/TL2 ternary, W2A8, native I2_S GEMM/GEMV in ggml fork | x86-64 AVX2 and ARM NEON documented; AVX512F compile guards exist, no VBMI/VNNI requirement found | 42,908 stars, 384 open issues, last commit 2026-07-27 | **E03 first**: gold ternary baseline on target ISA |
| T-MAC (`microsoft/T-MAC`) | `b7dd3dc51e69f7ebf25d6c1176f8824b2266eced` (2026-12-04) | MIT | C++ LUT kernel library + Python/codegen | Yes: int1/2/3/4 x int8/fp16/fp32 mpGEMM via lookup tables, W1.58A8 supported | Intel AVX2 and ARM documented; AVX512 path unverified | 1,013 stars, 45 open issues, pushed 2026-12-04 (CI pinning) | **E03 second**: LUT-method baseline; codegen-heavy integration |
| llama.cpp (`ggml-org/llama.cpp`) | `3e09b6332076c062356d4fd3201247cb2d2b8d7d` (2026-12-20 UTC) | MIT (plus `licenses/` for bundled code) | C/C++ runtime + ggml library, CLI/server | Yes: TQ1_0 (5 trits/byte, fp16 scale/256), TQ2_0, PTQ1_0 (scale/128), Q8_0 activations | Broad CPU dispatch incl. AVX2/AVX512/VNNI variants; per-type CPU kernel coverage at pin unverified in detail | 139,908 stars, 3,254 open issues, pushed same day | **E03 third**: ecosystem/format baseline; TQ1_0 is the format to beat or reuse |
| oneDNN (`uxlfoundation/oneDNN`) | `18182d5cacb8235e8e98c36f5fe1b7ca23e4e59a` (2026-12-16) | Apache-2.0 | C++ primitive library (matmul, conv, attention), Graph API | No ternary/pentary; s8/u8 and u4/s4 quantized matmul | Runtime ISA dispatch + JIT; optimized Xeon E5 v3+ and Xeon Scalable incl. Skylake generation, so both lab CPUs are in scope | 4,111 stars, 193 open issues, pushed 2026-12-20 UTC | E03 as INT8 dense baseline only; not a low-bit competitor |

## Per-candidate notes

### Quintrit — closest match, youngest project

Evidence: README, `docs/kernels.md`, `docs/architecture.md`,
`rust/README.md`, LICENSE, NOTICE at pin. `quintrit-core` is a kernel
crate (velurex encoding, activation tables, tiled layouts, SIMD GEMV,
threading; depends only on rayon per architecture doc);
`quintrit-format` reads GGUF ternary types I2_S/TQ1_0/TQ2_0/Q2_0;
`quintrit-runtime` is the transformer engine; server/C/Python wrap
them. Kernels compute the exact integer product of ternary weights and
int8 activations, with a portable scalar kernel and tests against an
independent i64 brute-force ground truth — the same oracle discipline
as E01. Five ternary weights per byte (1.60 bits/weight) matches
Computing's base-3 codec. Gaps: the AVX-512 kernel requires BW+VBMI
(`vpermb`), which Gold 6130 does not have, so on the AVX512 lab host
Quintrit would run its AVX2 kernel; batched/prefill fast path requires
AVX-512 VNNI or NEON dot product, otherwise prompt processing is
token-at-a-time per README. MSRV is Rust 1.98, edition 2024 — a
toolchain constraint for canon/PAQ-12. The repository was created
2026-11-10 with 0 stars; README claims release 0.3.0 and published
benchmarks (upstream claims, unverified here). NOTICE attributes ggml/
llama.cpp-derived layouts and routines under MIT; dependency and
provenance audit is P03. No pentary, no sparse formats documented.
Unknown: crates.io publication state, test/CI health at pin, unsafe
surface in SIMD leaves, maintenance continuity.

### Candle — integration host, ternary CPU path unproven

Evidence: README, workspace Cargo.toml (0.11.1, MIT OR Apache-2.0),
license files at pin. Minimalist Rust ML framework: CPU backend with
optional MKL, CUDA, Metal, quantized LLMs using llama.cpp quantized
types, GGUF examples, embeddable custom ops. That makes it the
natural Rust consumer if Computing ever ships a kernel crate. But the
only TQ1_0 evidence found at pin is in `candle-metal-kernels`
(quantized.metal); whether CPU quantized matmul executes TQ1_0/TQ2_0
at all is unverified, and no exact-integer ternary contract is
documented. Gaps: framework scope far beyond Computing's boundary;
adopting it as the kernel source is not supported by evidence.
Unknown: x86 ISA dispatch specifics, custom-op stability.

### tract — mature runtime, wrong layer

Evidence: README, LICENSE (MIT OR Apache-2.0), Cargo.toml (MSRV
1.91) at pin. ONNX/NNEF/TF inference from embedded ARM to GPU, Rust
library plus CLI, C API, Python and Go bindings, hand-rolled SIMD
micro-kernels (`tract-linalg`). Block-quantized storage and a Q4_0
W4A8 GEMV exist in `linalg`, and int8 quantized kernels exist, but no
ternary or pentary weight type is documented. It answers "how to embed
a model runtime in Rust", which Computing explicitly does not build.
Unknown: AVX2 vs AVX512 kernel selection on x86, custom-op extension
cost for a ternary type.

### mistral.rs — capable runtime, duplicates non-goals

Evidence: README, Cargo.toml (0.10.0, MIT, MSRV 1.95) at pin. Fast
Rust LLM inference: GGUF 2–8 bit, in-situ quantization, GPTQ/AWQ/HQQ/
FP8/BNB, paged attention, CUDA/Metal, CPU images, OpenAI-compatible
serving. TQ1_0/TQ2_0 appear in its GGUF type-id table; whether they
execute on CPU, and with what exactness, is unverified. Its center of
gravity (GPU serving, multimodal, continuous batching) is outside
Computing's CPU kernel boundary. Unknown: CPU ISA requirements,
ternary execution, kernel-level API reuse.

### BitNet-rs — pre-alpha, license inconsistency

Evidence: README and LICENSE at pin. README states pre-alpha, do not
use in production, coherent BitNet answer quality still under
validation, generated text is diagnostic; I2_S/QK256 scalar/AVX2/
AVX-512 diagnostics with hardware receipts; roughly 200 crates;
crates.io/docs.rs pending. The license story is inconsistent at pin:
root LICENSE is the MIT text with Microsoft copyright, the README
badge claims MIT OR Apache-2.0, GitHub metadata reports MIT. Until
that is resolved upstream, no code reuse. Its receipt/hardware-matrix
discipline is a useful reference for E02/E03 evidence format. Unknown:
which license actually governs which crates, AVX-512 sub-ISA needs,
path to coherent-output acceptance.

### BitNet (bitnet.cpp) — gold ternary baseline

Evidence: README, `src/README.md`, LICENSE (MIT) at pin. Official
1-bit LLM inference framework: I2_S (2 bits/weight), TL1/TL2 LUT
kernels, W2A8, native I2_S GEMM/GEMV integrated into its ggml fork,
configurable tiling/parallelism, GPU kernel separate. Documented
platforms x86-64 AVX2 and ARM NEON — both lab CPUs qualify on AVX2;
AVX512F appears in compile guards, no VBMI/VNNI requirement found.
Form is a full inference framework with Python setup/run scripts, not
a small embeddable kernel library; model terms are separate from the
MIT source. Last commit 2026-07-27 is older than other baselines;
whether that is stability or slowdown is unknown. Upstream speedup and
energy claims in README are not Computing evidence.

### T-MAC — LUT method baseline

Evidence: README, LICENSE (MIT) at pin; AVX2 evidence in
`docs/usage_deprecated.md` and `python/t_mac/platform.py` (located by
code search, not read in full). Kernel library for mixed-precision
matmul int1/2/3/4 x int8/fp16/fp32 without dequantization, via lookup
tables; supports W1.58A8 BitNet, W2A16, W4A16 GPTQ/GGUF on ARM and
Intel AVX2. Methodologically the closest non-Rust relative of a LUT
ternary kernel, and its GEMM (N>1) work was integrated into llama.cpp
for prefill per README news. Integration is codegen/TVM-flavored
(Python tooling, tuned kernel deployment), which is heavy to adopt as
a library; AVX512 support unverified. Recent push was CI action
pinning; kernel development cadence unknown.

### llama.cpp / ggml — format and ecosystem baseline

Evidence: README, `tools/quantize/README.md`, LICENSE (MIT) at pin.
TQ1_0 stores five trits per byte with an fp16 scale per 256 weights
(1.6875 bits/weight with metadata); PTQ1_0 uses scale per 128
(1.75 bits/weight) and round-trips exactly-ternary weights losslessly;
TQ2_0 is the 2-bit ternary layout. This is the incumbent format any
Computing codec must interoperate with or beat on measured bytes and
speed. Runtime scope (CLI, server, multimodal, many backends) is far
beyond Computing's boundary; ggml is the reusable layer, in C.
Per-type CPU kernel coverage and exactness vs an i64 oracle are
unverified here and belong to E03. Activity is the highest in the set;
issue volume (3,254 open) is the cost of that scale.

### oneDNN — INT8 dense baseline, not low-bit competition

Evidence: README, `README.x64.in`, LICENSE (Apache-2.0) at pin.
Optimized primitives (matmul, convolution, attention) for x64,
AArch64, RISC-V CPUs and Intel GPUs; s8/u8 and u4/s4 quantized
matmul; runtime ISA detection with JIT kernels; optimized for Xeon
E5 v3+ and Xeon Scalable from Skylake generation, covering both lab
CPUs. No ternary or pentary weight type: it bounds what a well-tuned
INT8 GEMM achieves on the same hosts, which is the honest denominator
for any low-bit speedup claim. C++ API and JIT codegen are adoption
costs if used directly from Rust. Unknown: s8 matmul performance on
Gold 6130 specifically — that is an E03 measurement, not a doc fact.

## Conclusions for E02/E03 and adopt/extend/build

1. **E02 (Rust) order: Quintrit first, Candle second.** Quintrit is
   the only candidate that already implements Computing's exact
   ternary x int8 contract in Rust with an i64-oracle test discipline.
   The qualification question is narrow and falsifiable: does
   `quintrit-core` at the pin reproduce E01 oracle results on AVX2,
   what does the AVX2 fallback cost on Gold 6130 where its AVX-512
   kernel cannot run (no VBMI), and how does token-at-a-time prefill
   behave at B>1 without VNNI? Candle qualifies as integration host
   and custom-op surface, not as kernel source. tract and mistral.rs
   are runtime references; BitNet-rs is excluded from adoption until
   its license inconsistency and pre-alpha status clear.
2. **E03 (non-Rust) order: BitNet, llama.cpp TQ1_0/PTQ1_0, T-MAC,
   oneDNN s8.** BitNet and llama.cpp define the ternary formats and
   AVX2 kernels to match; T-MAC bounds the LUT method; oneDNN s8 is
   the dense INT8 denominator. All four run on the lab ISA envelope
   as documented; none requires VBMI/VNNI for its documented CPU path
   (llama.cpp per-type dispatch to verify in E03).
3. **Adopt/extend is now the default hypothesis for ternary.** A
   standalone ternary kernel library would duplicate Quintrit's
   encoding, kernels, and GGUF transcoding, and compete with
   llama.cpp's format incumbency. The remaining build justification
   would have to come from measured gaps: AVX512F/BW-without-VBMI
   kernels for Gold-class servers, batched GEMM without VNNI,
   adaptive sparse layouts, or pentary weights — none of which any
   candidate documents. Each is a hypothesis for E02/E03 receipts,
   not a conclusion of this inventory.
4. **Pentary remains unserved and unproven.** No candidate documents
   five-level weights. That is simultaneously the only clear white
   space and the riskiest lane (no mature pentary model, per
   governance.md). P02 does not resolve it; model-quality evidence
   would be required before pentary justifies building.
5. **Risks:** Quintrit's youth and single-maintainer profile
   (created 2026-11-10, 0 stars) and Rust 1.98 MSRV; NOTICE/provenance
   obligations from ggml-derived material (P03); BitNet-rs license
   inconsistency; format lock-in to GGUF block layouts and fp16 group
   scales vs Computing's exact-integer contract; lab hardware still
   unverified, so every ISA statement above is documentary, not
   measured.

## Open questions for the owner

- Is Quintrit's Apache-2.0 + NOTICE posture acceptable as an adoption
  target, subject to P03 audit, or is independent implementation a
  hard requirement regardless of E02 results?
- Does the AVX512F/BW-without-VBMI gap on Gold 6130 count as a
  build/extend justification if E02 shows the AVX2 fallback is the
  bottleneck, or is AVX2-class performance acceptable on that host?
- Pentary: keep as research lane pending model evidence, or drop from
  the first milestone scope?
- Rust toolchain: is MSRV 1.98 / edition 2024 (Quintrit) admissible
  under the future PAQ-12 profile, or must candidates build on a
  pinned older toolchain?

## Unknowns register (explicit)

- No candidate was built or run; all ISA and exactness statements are
  from upstream documentation at the pins above.
- Crates.io/release artifact state, CI health, and unsafe-code surface
  were not audited for any Rust candidate.
- Transitive dependency licenses and model/checkpoint terms: P03.
- Candle CPU TQ1_0/TQ2_0 execution, mistral.rs ternary execution,
  tract x86 SIMD selection, T-MAC AVX512, BitNet-rs AVX-512 sub-ISA:
  unverified.
- Lab host configuration (E5-2680 v4, Gold 6130) remains unverified;
  absent hardware is BLOCKED, not PASS, per qualification.md.
- PAQ-12 Rust qualification is incomplete; no Rust PASS is claimed.
