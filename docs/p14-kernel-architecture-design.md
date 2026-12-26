# P14 Kernel architecture design

Historical CPU kernel design remains intact. [M3.G local GPU qualification](gpu-qualification.md) qualifies a separate existing CUDA execution path against the same oracle before any custom kernel or product backend decision.

Status: planning only, drafted 2026-12-20 (America/Chicago) under owner
GO for this package. This document designs kernels; it authorizes no
implementation, no measurements, and no lab claims. The P07
recommendation remains preliminary and unconfirmed. E04 final product
decision and all execution beyond recorded bounded owner GO exceptions
remain on HOLD, and lab hardware remains unverified (P11), so every
statement about Gold 6130 / E5-2680 v4 performance stays BLOCKED.
Depends on P08 (numerical API contract) and P13 (representation);
reads with P06 (Rust conventions, unsafe policy), P09 (benchmark
protocol), P10 (oracle verification), and the E02/E03 receipts.

## The order of construction: scalar first, always

Kernels are designed, and if ever built, built in this order. No step
is skipped because a faster one looks obvious.

1. **Scalar reference.** The E01 i64 oracle is the semantic reference:
   exact `Y[B,M] = X[B,K] · W[M,K]^T`, checked arithmetic, no
   saturation, no wrap, malformed input is a typed error. Every other
   variant is defined as "produces exactly this output", never as
   "approximately this output". The scalar path is also the permanent
   portable fallback on any CPU, including unknown ones.
2. **Admitted upstream behind the contract.** Quintrit wide paths
   (E02) and BitNet I2_S (E03, corrected wrapper in PR #19) are the preferred existing ternary candidates,
   wrapped by our validation so upstream panics and shape constraints
   never reach the consumer (P08 upstream mapping). This is the
   adopt/extend default from P07; designing our own kernel does not
   displace it.
3. **Own SIMD candidates**, only for a measured gap (see Admission
   below), one lane at a time, each starting from a scalar-equivalent
   formulation proven against the oracle before any intrinsic is
   written.

A design that cannot state its scalar equivalent does not proceed.

## Candidate lanes and their admission conditions

Each lane is a hypothesis with a gate, not a roadmap commitment.
Admission to implementation requires all of: owner GO naming the
lane, a verified lab host (P11 machine report), P09-preregistered
shapes, and the P07 value bar (≥1.5x versus the best admitted
baseline on verified lab hardware, or a meaningful memory/energy
advantage, at ≤1% quality degradation on an owner-approved metric).

- **AVX2 ternary (own).** Both lab CPUs have AVX2, and BitNet already
  has an AVX2 GEMM path admitted with the exactness fences in PR #19, while Quintrit's AVX2
  wide GEMV repeats per token at B>1 (E02). An own AVX2 kernel is
  therefore justified only by the density lane: 5-trit packing
  (1.6 bits/weight pure packing, P13) with true batched processing,
  measured against BitNet AVX2 including packing and metadata cost.
  Reimplementing plain AVX2 ternary GEMV/GEMM at 2 bits/weight is
  duplication and is not admitted.
- **AVX512F/BW without VBMI/VNNI (own).** The structural gap: Gold
  6130-class CPUs have AVX512F/BW but no VBMI/VNNI, Quintrit's
  AVX-512 path requires VBMI, and BitNet has no AVX512-without-VNNI
  variant, so the wide units idle (E02/E03). Design constraints: no
  VBMI byte-permute LUT tricks, no VNNI dot-product; widening must
  come from F/BW shuffles, blends, and `maddubs`/`madd`-class
  widening with proven accumulator bounds. This lane is void on any
  host where VBMI/VNNI is present, because admitted upstream already
  covers it; dispatch must therefore distinguish "AVX512F/BW only"
  from "AVX512 + VBMI/VNNI" as different variants, not one
  "AVX-512" bucket.
- **Batched GEMM without VNNI.** Already served by BitNet AVX2
  (E03); not an open gap by itself. It becomes a lane only combined
  with density (above) or AVX512F/BW (above). Repeating a GEMV per
  token is never presented as batched processing (P09 scenario
  naming).
- **Adaptive sparse.** Hypothesis only. Admission requires a real,
  admitted density distribution from a real workload (P13 deferred
  bitmap/block-sparse for exactly this reason), a break-even density
  measured under P09 including index/metadata bytes, and a planner
  rule (P16) that falls back to dense below break-even. Zero-skipping
  that wins only on synthetic sparsity is not admitted.
- **Pentary.** Hypothesis only, gated before kernel work on a
  testable quality claim: an admitted model and an owner-approved
  quality metric (P01 C10, P07 lane d). The scalar oracle and P13
  base-5 packing already define pentary semantics exactly; no SIMD
  design work is admitted until the quality gate can be tested at
  all. Pentary accumulator bounds are stricter (term ≤256, P08).

## Dispatch: decided once, in the planner

- CPU capability is probed once per process/plan, never per call and
  never inside a hot loop: ISA features **and** OS vector-state
  support (e.g. XCR0 for AVX/AVX-512 state), because a CPU flag the
  OS does not save is an illegal-instruction path. No unsupported
  instruction path may exist: a variant is selectable only when every
  instruction it contains is proven executable on the probed host.
- The planner (P06 DAG) turns shape, format version, density, and
  probed ISA into an immutable plan naming exactly one kernel
  variant, tile sizes, scratch size, and padding. Inner loops use
  static dispatch on that plan; `dyn Trait` does not appear in hot
  paths (P06).
- Fallback is total: any shape, format, or host the fast variants do
  not cover routes to the scalar reference or returns a typed
  `Unsupported*` error. There is no "best effort" inexact route.
- Variant selection is recorded in diagnostics (which variant ran,
  why), so a benchmark receipt can never silently mix paths (P09).

## Tiling, GEMV/GEMM, and tails

- B=1 (GEMV) and B>1 (GEMM) are distinct design points with distinct
  tiling: GEMV is memory-bound and row-parallel; GEMM reuses weights
  across B and tiles B×M. A GEMM design must state its B-tile and
  M-tile and the scratch each needs; scratch is declared by the plan
  and allocated outside the hot loop. No allocation, IO, logging, or
  locks in any hot loop (P06, backlog acceptance).
- Tails are handled by construction, not by hope: K-tails use the
  P13 canonical zero-weight padding (padded activations zero, padded
  outputs discarded, P08), M/B-tails use zero rows/columns the same
  way, and every tail combination is an oracle test case (P10 G6/G7),
  including K or M one past a tile multiple.
- Upstream tile constraints (Quintrit M multiple of 32/64, BitNet K
  multiple of 128) are absorbed by planner padding with the padding
  cost counted in prepare/kernel accounting, never exposed as
  consumer shape restrictions (P08).

## Accumulators and overflow

The P08 bounds are the design contract, restated as kernel rules:

- Semantic result is exact i64; term bound 128 (ternary) / 256
  (pentary) including the `i8::MIN` corner.
- Narrower internal accumulators (i16 lanes, i32 partials, f32
  transport) are admitted only with a written bound proof per tile:
  e.g. i32 partial over a K-tile of length T requires
  `128*T <= 2^31 - 1` ternary (`256*T` pentary), with widening to i64
  before the bound can be crossed; f32 transport requires every
  value including partials `|v| <= 2^24` (K ≤ 131072 ternary,
  K ≤ 65536 pentary) unless a tighter proven bound is recorded.
- **Saturating arithmetic is forbidden in every lane**, including
  intermediate LUT entries and `maddubs`-class i16 lanes whose
  saturation must be proven unreachable by the tile bound, not
  assumed away. The Quintrit non-wide LUT path (48,768 returned where
  81,280 is exact, E02/P10 G5) is the canonical failure: planner
  policy forbids selecting it, and any own design containing a
  saturating step without a reachability proof is rejected at
  design review, before code.
- BitNet at the E03 pin is not intrinsically exact for all admitted
  full-range inputs: untiled GEMV at K=16384, X=-128 and W=+1 returned
  +2097152 instead of -2097152. PR #19 limits every native invocation
  to 15 blocks (1920 columns, i16 lane bound 15*8*256=30720), applies
  correction per tile and accumulates exact i64 partials. Raw code*X
  has magnitude bound 256 per term before correction, not 128.
  The narrow Quintrit path and unfenced BitNet path remain excluded;
  old E03 timings are not corrected-wrapper timings.
- Summation order is free (exact integer addition cannot round), so
  tiling/threading/vectorization need no determinism apology; output
  is bit-identical across variants and thread counts, and a variant
  that cannot promise that is non-conforming.

## Unsafe boundaries

P06 policy is binding and is not relaxed by this design:

- Default `#![forbid(unsafe_code)]`. Relaxing it for a SIMD leaf is
  an owner-level decision recorded with the lane's GO, not a PR
  detail.
- Each unsafe leaf is the smallest intrinsic sequence that does the
  work, inside a safe wrapper that validates shapes, bounds,
  alignment, aliasing (no output/input overlap, P08), and accumulator
  range **before** the unsafe block, with a `// SAFETY:` comment
  naming every invariant the wrapper established.
- ISA/OS-state verification happens once in the planner; a leaf
  never probes, never assumes, and is unreachable on a host that
  failed the probe.
- Proof obligation per leaf: elementwise equality against the E01
  oracle across the P10 golden vectors, edge matrix, exhaustive
  small cases, tails, extrema (`-128`), and densities, plus
  Miri/sanitizers where applicable. "Tests passed on the shapes we
  tried" is not the proof; the P10 verdict vocabulary applies
  (pass/fail/blocked/unknown, unknown never rounds up).
- Upstream unsafe stays upstream behind P03 admission at a pin; its
  presence does not license unsafe in this crate.

## Build versus adopt: the decision this design must not prejudge

Designing a lane is not deciding to build it. Before any own-kernel
implementation GO, the following must be on record:

1. The gap is measured on a verified lab host under P09, against the
   best admitted baseline for that scenario (BitNet AVX2 for batched,
   Quintrit wide for Rust embedding/density), with packing, padding,
   and metadata counted — VM numbers rank hypotheses, they do not
   justify build (P07 evidence gate).
2. Extending upstream (preferably contributing the gap fix upstream,
   P07 extend option) was considered and rejected for a recorded
   reason, or adopted as the route instead of a local kernel.
3. The lane clears the P07 value bar on preregistered shapes after a
   fair, pre-agreed tuning budget.
4. A first consumer exists (P04 Q1); a kernel without a caller is
   research, labelled as such, not product work.

## Kill criteria

The P07 kill criteria apply per lane and are restated here as design
exit conditions. A lane is killed, not paused, when measured:

1. **No lab delta** versus the BitNet AVX2 baseline by the value bar
   on P09 shapes after the agreed tuning budget.
2. **Quality failure**: pentary/sparse degradation beyond the
   owner-approved threshold, or no admissible model/metric exists.
3. **Correctness failure**: any silent inexactness (saturation, wrap,
   unbounded f32) not excluded by construction and oracle tests.
4. **IP failure**: the lane needs excluded material (ZVD, BitNet-rs,
   unverified weights) or an unresolved D08 at distribution.
5. **Upstream closes the gap**: an admitted candidate ships the
   feature exactly; the lane converts to adopt and local work stops.
6. **No consumer** named by the E04 checkpoint.

Kill means: record the measurement in a receipt, mark the lane closed
in the backlog, reopen only on new evidence.

## What this specification does not do

- It writes no kernel code, takes no measurements, and makes no
  performance claim on any hardware, lab or otherwise.
- It does not confirm the P07 recommendation, choose a lane, or
  authorize E04 or any E-package; those remain the owner's.
- It does not relax the unsafe policy, admit new dependencies, or
  change the P08 contract or P13 format; a design needing any of
  those is a new proposal, not an implementation detail.
- Executor lifecycle/concurrency is P15; planner/adaptive policy is
  P16. This document fixes only kernel variants, dispatch, tiling,
  accumulator, and unsafe-boundary rules those packages consume.

## Acceptance check (backlog P14)

- Scalar-then-SIMD order, tiling, GEMV/GEMM distinction: specified.
- Safe CPU dispatch wrappers and ISA contract: probe once (ISA + OS
  vector state), plan names one variant, total scalar fallback.
- Unsafe boundaries: P06 policy restated with per-leaf proof
  obligations against the oracle.
- No unsupported instruction path: variant selectable only when every
  instruction is proven executable on the probed host.
- Hot loop allocation/IO prohibited: stated for every variant.
