# P07 Preliminary build/reuse decision (ADR-001, provisional)

Status: drafted 2026-12-20 (America/Chicago). Preliminary only.
**Owner decision required.** This record recommends a direction; it
does not decide it, does not freeze product scope, and does not
authorize implementation. E04 (final build/reuse go/no-go) remains
`HOLD_OWNER_GO`, as does every other E-package beyond the narrow
E01/E02-Quintrit/E03-BitNet extensions already recorded in
`docs/owner-decisions.md`. Lab performance claims remain **BLOCKED**
(P01 C06: lab hosts unverified).

Inputs: P01 provenance and claim register, P02 competitive inventory,
P03 IP/supply-chain admission, P04 product boundary, P05 canon
crosswalk, P06 Rust conventions, E02 Quintrit qualification receipt,
E03 BitNet baseline receipt. All measurements cited were taken on
one AMD EPYC 9D25 VM, not on lab hardware; they rank candidates and
expose gaps, they do not license lab conclusions.

## Hard gates (apply before any scoring)

1. **IP gate.** Only P03-admitted material may be adopted or extended:
   Quintrit `quintrit-core` at pin (Apache-2.0 + NOTICE) and BitNet
   at pin (MIT, ggml fork provenance diff before code reuse), both
   admitted-with-obligations. ZVD, BitNet-rs, and all model weights
   are excluded regardless of technical merit. Computing's own
   license is undecided (D08 open, not OSS, `publish = false`).
2. **Correctness gate.** Any adopted, extended, or built kernel must
   match the E01 exact i64 oracle element-for-element on every
   compatible case, with incompatible cases named, not hidden. E02
   already found one silent-failure mode to exclude (Quintrit
   non-wide LUT path saturates at full int8); silent saturation,
   wrap, or cast anywhere is disqualifying.
3. **Evidence gate.** No claim about Gold 6130 / E5-2680 v4 behaviour
   until those hosts are verified and measured. VM numbers are
   ranking evidence only.

## What the evidence says so far

- Ternary × int8 is solved, exactly, by admitted upstream. Quintrit
  (Rust, 5 trits/byte) is exact on its wide AVX2/AVX-512/batch-VNNI
  paths; BitNet I2_S (2 bits/weight) is exact in AVX2-only and VNNI
  builds and, unlike Quintrit, has a real tiled batched AVX2 GEMM
  without VNNI.
- On lab-reachable ISA (AVX2) in the VM ranking, BitNet is the
  stronger baseline: B=1 M=K=4096, 0.310 ms vs Quintrit AVX2
  0.600 ms; B=16, 3.917 ms vs Quintrit per-token repeat 9.465 ms.
  The "batched GEMM without VNNI" gap predicted in P02/E02 is
  therefore **closed by BitNet**, not open.
- Remaining measured or structural gaps, none yet proven valuable:
  1. AVX512F/BW without VBMI/VNNI (Gold 6130 class): both admitted
     upstreams fall back to AVX2 there; the wide units idle.
  2. 5-trit density (Quintrit/llama.cpp TQ1_0 packing: 5 weights
     per byte = 1.6 bits/weight vs 2 bits/weight for I2_S, i.e.
     20% smaller by pure packing; the real memory saving must be
     measured together with metadata — scales, alignment, and
     auxiliary structures — so the pure figure is not a memory
     measurement) combined with a batched AVX2 kernel: density exists,
     batch exists, not in the same admitted kernel.
  3. Adaptive sparse execution: no admitted candidate measured;
     value depends on density distribution of a real model.
  4. Pentary weights {-2..2}: documented by none of the nine P02
     candidates, no model, no quality data (P01 C10, untested).
     Simultaneously the only white spot and the riskiest premise.
- Costs of adoption are real but bounded: Quintrit is young (single
  maintainer), MSRV 1.98/edition 2024, panic-based shape errors,
  M multiple of 32/64, f32 output exact only for K ≤ 131072, codec
  not byte-compatible with E01 base3, NOTICE obligations. BitNet is
  a framework form factor with compile-time ISA dispatch, K multiple
  of 128, whole-tensor scale only, and a personal-account ggml fork.

## Options, honestly

### Adopt (use admitted upstream behind the P04 contract)
Fastest path to a working ternary kernel; correctness and IP gates
already pass at pins. We would own the contract, validation, and
error vocabulary (P04/P06) and hide upstream behind the kernel role.
Costs: upstream shape/format constraints become our constraints;
Quintrit's youth and MSRV, or BitNet's form factor and fork, become
our maintenance surface; no differentiation beyond integration.

### Extend (adopt, plus close one measured gap, preferably upstream)
Adopt as above, and treat exactly one gap as the research surface:
AVX512-without-VBMI, or 5-trit density with batched AVX2, or
adaptive sparse, or pentary. Contribution upstream is preferred
where the gap is generic (project goal, P04); a local extension
behind our contract is the fallback. This is the only option under
which writing kernels is justified by evidence rather than by
preference.

### Build (standalone Computing kernel/engine)
Not justified by anything measured. A new ternary kernel would
duplicate Quintrit, compete with the llama.cpp TQ1_0 format, and
start behind the BitNet AVX2 baseline on lab-reachable ISA. Build
becomes arguable only if a gap above is measured on lab hardware,
cannot be closed upstream, and clears the value bar below.

### Stop
Defensible if the owner does not value the remaining gaps, cannot
provide lab hardware or a first consumer, or prefers to spend the
budget elsewhere. Stopping costs the option value of the pentary /
sparse hypotheses, which are currently untested, not disproven.
The receipts, oracle, and this record remain reusable either way.

## Recommendation (preliminary, for owner decision)

**Adopt/extend for ternary; build only for a measured gap; do not
build a competing ternary engine.** Concretely, as a provisional
scope for E04 to confirm or overturn:

- Default hypothesis: admitted upstream (Quintrit core for the Rust
  form factor and density, BitNet as the performance baseline to
  beat) behind the P04 contract, with our validation and typed
  errors in front of upstream's panic/shape constraints.
- Research surface, at most one lane at a time, chosen by the owner:
  (a) AVX512F/BW without VBMI on Gold-class hardware;
  (b) 5-trit density with batched AVX2;
  (c) adaptive sparse on a real density distribution;
  (d) pentary, gated first on a quality hypothesis that can be
  tested at all (model + metric), before any kernel work.
- Explicitly out of provisional scope: standalone engine, new wire
  format competing with TQ1_0/I2_S, model serving, tokenizer,
  runtime, and any use of excluded material.

## Value bar and kill criteria (measurable)

The owner-proposed bar (P01 C11) stands until the owner changes it:
≥1.5x versus the best admitted baseline on verified lab hardware,
or a meaningful memory/energy advantage (30% energy stretch), at
≤1% quality degradation on an owner-approved metric. A lane is
killed, not merely paused, when any of these is measured:

1. **No lab delta.** On verified Gold 6130 / E5-2680 v4, the lane's
   best exact kernel does not beat the BitNet AVX2 baseline by the
   bar above on the preregistered shapes (P09 protocol), after a
   fair tuning budget agreed before measuring.
2. **Quality failure.** Pentary/sparse quality degradation exceeds
   the owner-approved threshold, or no testable quality metric and
   model can be admitted under P03 at all.
3. **Correctness failure.** Any silent inexactness (saturation,
   wrap, unbounded f32 accumulation) that cannot be excluded by
   construction and oracle tests.
4. **IP failure.** The only way forward needs excluded material,
   unverified weights, or a license posture the owner will not take
   (D08 unresolved at distribution time also kills distribution,
   though not local research).
5. **Upstream closes the gap.** Quintrit, BitNet, llama.cpp, or
   another admitted candidate ships the gap feature exactly; the
   lane then converts to adopt, and local kernel work stops.
6. **No consumer.** No first consumer (P04 Q1) is named by the E04
   checkpoint; research without a caller does not become a product.

Kill means: record the measurement in a receipt, mark the lane
closed in the backlog, and do not reopen without new evidence.

## What must change before the final E04 decision

- Lab hosts verified (access or CPUID) and E02/E03 kernels re-run
  there; until then every lab statement stays BLOCKED.
- Remaining E03 scope decided by owner GO or explicitly dropped:
  T-MAC, llama.cpp TQ1_0/PTQ1_0, oneDNN s8 denominator.
- E02 remainder (Candle as integration host) run or dropped.
- Owner inputs: first consumer (P04 Q1), delivery form (Q2),
  license D08 (Q3), quality metric/dataset (Q5), and which single
  research lane, if any, is worth funding.
- Benchmark protocol preregistered (P09) before any number is used
  to justify build.

## Owner decision required

This record asks the owner to confirm, amend, or reject the
recommendation above. Until then: no product scope freeze, no
implementation authorization, no performance claim. Planning
packages that do not prejudge E04 (P08 numerical API contract, P09
benchmark protocol) may proceed as planning only.
