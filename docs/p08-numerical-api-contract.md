# P08 Numerical API contract

Status: drafted 2026-12-20 (America/Chicago). Planning only. Package
P08, milestone M1, task RUST-15, depends P04. This document specifies
the numerical contract a future Computing library would expose; it
authorizes no code, no benchmark run, and no lab access, and it does
not confirm the P07 preliminary recommendation (owner decision
pending; the external review of P07 is recorded as an external check
only). E04 final product decision remains on HOLD; subsequent bounded integration GO exceptions are recorded in owner-decisions.md. See [current status](implementation-status.md).

Inputs: P04 product boundary (validate → prepare → plan → execute),
P06 Rust conventions (proposed, not canon-approved), the E01 oracle
crate as the semantic reference, E02 Quintrit and E03 BitNet receipts
as evidence of what admitted upstream actually accepts, and the P09
benchmark protocol, which was registered provisional on this contract
and is checked against it at the end of this document.

## The operation

The core operation is exact integer matrix multiplication

```text
Y[B, M] = X[B, K] · W[M, K]^T
Y[b, m] = sum over k of X[b, k] * W[m, k]
```

- `X` — activations, `i8`, full range `-128..=127` admitted,
  including `i8::MIN`. No activation value is special, clipped, or
  excluded.
- `W` — discrete weights, one of two kinds, never mixed in one call:
  ternary `{-1, 0, 1}` or pentary `{-2, -1, 0, 1, 2}`. Values outside
  the kind's set are unrepresentable in validated types and rejected
  at construction (`Error::InvalidWeight` in E01).
- `Y` — exact integer result, `i64` semantics (see Accumulation).
  B = 1 is GEMV, B > 1 is GEMM; one contract covers both, and a
  per-token repeat is an execution strategy, not a different
  operation or a different result.

Scaling is not part of the core operation. The exact integer `Y` is
the contract's output; applying scales is a separate, explicit
epilogue phase with its own rules (see Scales). A consumer who needs
only exact integers never pays for, or is surprised by, floating
point.

## Shapes, layout, strides

- All matrices are dense and row-major. The logical stride of a
  matrix is its column count; there are no strided, transposed, or
  broadcast views in this version of the contract. A consumer holding
  strided data copies or repacks outside the core, or a future
  contract version admits views explicitly. Nothing is silently
  reinterpreted: a slice whose length is not exactly `rows * cols`
  (checked multiplication) is `LengthMismatch`, and a shape product
  that overflows `usize` is `ShapeOverflow`.
- `B`, `M`, `K` are `usize`. There is no contract-level cap below the
  overflow and memory-limit rules below; practical caps come from
  resource limits, stated per plan, not from hidden constants.
- Inner dimensions must agree: `X` columns = `W` columns = `K`,
  otherwise `InnerDimensionMismatch` before any arithmetic.
- Alignment: inputs require only their element alignment (`i8`,
  validated weight types). Prepared weights may impose internal
  alignment, satisfied inside prepare and counted in prepared memory;
  the consumer is never required to over-align a borrowed slice.
- Backend tile constraints (Quintrit M multiple of 32/64, BitNet K
  multiple of 128) are **not** contract constraints. They are planner
  concerns handled by padding or variant choice (see Upstream
  mapping). The contract accepts every shape the rules above accept.

## Zero-length policy

Empty shapes are valid, explicit, and never errors, provided the
declared shapes are mutually consistent (E01 semantics, kept):

- `B = 0` or `M = 0`: `Y` is empty. No element is written.
- `K = 0` with `B, M > 0`: every `Y[b, m]` is exactly `0` (empty sum).
- Consistency still applies: lengths must match shapes, `K` must
  agree on both sides, and scale metadata must match the group count
  rule below even when the output is empty. Validation does not get
  skipped because a dimension is zero.
- A zero dimension never licenses reading the backing slices; empty
  slices with nonzero declared shape are `LengthMismatch` as usual.

## Accumulation and overflow

- Semantic accumulator: `i64`, exact. Each term is bounded:
  `|X * W| <= 128` ternary, `<= 256` pentary (the `i8::MIN` corner:
  `-128 * -2 = 256`). Hence `|Y[b, m]| <= 128*K` ternary and
  `<= 256*K` pentary, and the exact result fits `i64` for every `K`
  that can exist in memory (`K <= (2^63 - 1) / 256` is not a binding
  constraint). The bound is the proof; checked arithmetic is the
  enforcement. Overflow, if it ever occurred, is `Error::Overflow`,
  never wrap, saturation, or a lossy cast.
- Internal accumulators narrower than `i64` are an implementation
  detail admitted only with a proven bound: a partial sum over a
  K-tile of length `T` fits `i32` iff `128*T <= 2^31 - 1` (ternary,
  `T <= 16_777_215`) or `256*T <= 2^31 - 1` (pentary,
  `T <= 8_388_607`), with widening to `i64` before the bound can be
  crossed. Saturating intermediate arithmetic (the Quintrit non-wide
  LUT failure mode, E02) is disqualifying at any tile size.
- Summation order does not affect the exact integer result. Any
  tiling, threading, or vectorization that preserves exactness is
  conforming; determinism of `Y` across thread counts and variants
  is guaranteed because integer addition here cannot round.
- Checked size arithmetic everywhere a size is computed: `B*K`,
  `M*K`, `B*M`, byte counts, group counts, scratch sizes, and padded
  shapes. Every product and sum is checked; failure is a typed
  `ShapeOverflow` / resource-limit error before allocation, never a
  wrapped allocation size.

## Exactness guarantee and where f32 is admissible

- Guarantee: on `Ok`, every `Y[b, m]` equals the E01 oracle value
  element-for-element. There is no tolerance, no "mostly exact", and
  no approximate mode inside the core contract. Approximation enters
  only through explicitly separate doors: quantization of float
  weights before prepare (lossy, consumer-visible), and the scaled
  epilogue below.
- An `f32` output or accumulator is admissible only as a transport
  for an exact integer, and only when exactness is proven in advance:
  every integer that passes through `f32`, including partial sums,
  must satisfy `|value| <= 2^24`. By the term bound that means
  `K <= 131_072` ternary (`128 * 131_072 = 2^24`) or `K <= 65_536`
  pentary, unless a tighter data-dependent bound is proven and
  recorded. Note this is stricter than the E02 receipt's bound,
  which used 127; the contract admits `-128`, so the contract bound
  uses 128.
- If the bound cannot be proven for a shape, the planner must choose
  an `i64`-output variant or return a typed unsupported/overflow
  error. It must never return an `f32` result that merely happens to
  be close. Conversion `f32 -> i64` in an epilogue is checked
  (finite, integral, in range); a non-integral or out-of-range value
  is an error, not a truncation.
- `f64` appears only in the scaled epilogue, never as an accumulator
  for the exact core.

## Scales

Scales convert the exact integer result into an approximate real
value. They are metadata with their own validation, applied in the
epilogue, after exact accumulation, and accounted separately in any
timing (P09 phase accounting).

- Forms admitted by the contract:
  - **Unit scales** (no scaling): the E01/E02/E03 qualified case.
  - **Whole-tensor weight scale**: one scale for all of `W`
    (BitNet I2_S form).
  - **Per-row weight scales**: one scale per output row `m`.
  - **Group scales**: one scale per `(m, g)`, where `g` indexes
    K-groups of a declared group size `G >= 1`; group count is
    `ceil(K / G)` (for `K = 0`, zero groups and no scale entries).
    The last group may be short; it is not padded semantically.
    Whole-tensor and per-row are the `G >= K` special cases, not
    separate mechanisms.
  - **Activation scale**: one scale for `X` as a whole, or per row
    `b` where a backend provides it (BitNet per-column form). The
    contract does not admit per-element activation scales.
- Semantics: with group scales the exact partial sums
  `P[b, m, g] = sum over k in group g of X[b, k] * W[m, k]` are
  computed exactly in `i64`, and the scaled output is
  `act_scale[b] * sum over g of weight_scale[m, g] * P[b, m, g]`,
  accumulated in `f64` in ascending group order. That order is part
  of the contract so scaled results are reproducible; the scaled
  result is still approximate and carries no exactness guarantee.
- Scale values are `f64` at the contract boundary (a backend storing
  `f32` scales widens exactly). Every scale must be finite and
  strictly positive; zero, negative, NaN, and infinite scales are
  `InvalidScale` at validation, before prepare. Scale count must
  match the declared form exactly; a mismatch is `LengthMismatch`,
  never broadcast or truncated silently.
- Where applied: never inside the exact kernel, never folded into
  packed weights invisibly. If a backend's kernel inherently
  includes a correction term (BitNet computes `sum(code * x)` and
  the caller subtracts `sum(x)`), that correction is part of the
  exact integer epilogue and happens before scaling, in `i64`.
- Defaults: none. The contract does not choose group size, scale
  dtype on disk, or calibration method; those are consumer/quantizer
  decisions. Pentary and group-scaled workloads need their own
  quality evidence (P07); this contract only fixes their arithmetic.

## Errors

One typed, exhaustive error vocabulary at the boundary, owned by
`contract` (P04/P06). Malformed input is a typed error, never a
panic, never a silent fix-up. Variants, extending the E01 set:

| Error | Raised when |
|---|---|
| `InvalidWeight` | discrete weight outside its kind's set |
| `InvalidCode` | packed byte outside the codec's valid range (ternary 243..=255, pentary 125..=255) |
| `LengthMismatch` | slice/scale count does not match declared shape/form |
| `InnerDimensionMismatch` | `X` and `W` disagree on `K` |
| `ShapeOverflow` | a shape/size product overflows `usize` |
| `Overflow` | exact result not representable (defensive; see bound proof) |
| `InvalidScale` | scale non-finite, zero, or negative |
| `UnsupportedShape` | shape valid in contract but no admitted variant can run it and padding is not possible within limits |
| `UnsupportedScaleLayout` | scale form valid in contract but the selected backend cannot honour it exactly as specified |
| `UnsupportedIsa` | plan requires an instruction the host cannot execute (planner must fall back instead where a fallback exists) |
| `ResourceLimit` | declared memory/scratch/thread limit would be exceeded, checked before allocation |
| `Cancelled` | execution cancelled between tiles |
| `WorkerFailure` | a worker thread failed; no partial result is presented |

Errors carry the facts needed to act (expected vs actual, declared
vs required). IO errors do not exist in the core; they belong to the
external layer and are never wrapped into this vocabulary.

### Output validity

- On `Ok`, all `B * M` outputs are written and valid.
- On any `Err`, the output buffer's contents are **invalid and must
  not be read** — including cancellation and worker failure. No fake
  zeros, no partial-success flag. A consumer needing atomicity wraps
  execution with its own double buffer; the contract does not
  promise rollback.

## Ownership, lifetimes, aliasing

- `X` is borrowed for the duration of execute; the library does not
  retain it. Validated views borrow; they do not copy.
- Prepared weights are owned, immutable after prepare, and shareable
  across threads and calls (`Send + Sync` in Rust terms). Their
  lifetime is independent of the discrete weights they were packed
  from. Reuse across calls is the intended pattern; preparation cost
  is paid once and reported separately (P04/P09).
- A plan is owned and immutable: variant, tiles, thread count, and
  scratch size are fixed at plan time. Changing any of them is a new
  plan, not a mutation.
- Output and workspace are exclusive mutable borrows for the call.
  Output must not alias `X`, prepared weights, or workspace; in Rust
  this is enforced by borrowing, and any future FFI surface must
  state and check the same rule. In-place execution (`Y` overwriting
  `X`) is not admitted.
- No global mutable state, no hidden caches keyed by shape, no
  allocation in the hot loop. Scratch is caller-provided or
  plan-allocated once, sized by the plan, and its size is a reported
  fact, not a surprise.

## Threading

- Execute may parallelize over `B` and `M` tiles. The exact result
  is identical for every thread count. Thread count is a plan
  parameter with a stated maximum; nested oversubscription (library
  threads inside consumer threads beyond the plan) is forbidden.
- Cancellation is cooperative, checked between tiles, and yields
  `Cancelled` with invalid output. Worker failure yields
  `WorkerFailure`, never a silently truncated result.
- Prepared weights and plans are shareable; workspace and output are
  per-call. Two concurrent executes sharing prepared weights and a
  plan, with distinct outputs/workspaces, are conforming.

## Memory limits

- Prepare reports prepared bytes including scales, metadata,
  alignment padding, and LUTs — the same accounting P09 requires for
  memory claims. Pure packing arithmetic (1.6 vs 2 bits/weight) is
  not a memory measurement.
- Plan reports scratch bytes. Consumer-supplied limits on prepared
  bytes, scratch bytes, and thread count are checked before
  allocation; exceeding one is `ResourceLimit`, raised before any
  partial allocation is presented as success.
- Out-of-memory is a typed limit error where the platform allows
  reporting it; allocation failure must not become a panic on
  consumer-controlled sizes. Sizes derived from consumer shapes are
  checked against limits before allocation is attempted.

## Prepared format versioning

- Every prepared-weights value carries an explicit format version
  and weight kind. Unknown versions are rejected, never guessed.
  Format changes are breaking unless a reader for the old version is
  kept and tested.
- Canonical tails: padding weights added for tile/block alignment
  are the zero weight, padding activations are zero, and padded
  outputs are discarded, never returned. The E01 codecs define digit
  order (first weight is the least significant digit) and invalid
  code ranges; a prepared format that differs (Quintrit planar,
  BitNet I2_S planar) is a different versioned format, not an
  interchangeable encoding. No silent transcoding between formats.
- Prepared weights are an in-memory contract, not a disk format.
  Serialization, if ever admitted, needs its own versioned spec
  (endianness: little-endian for multi-byte metadata; packed bytes
  are order-defined by the codec). GGUF/TQ1_0/I2_S file compatibility
  remains a consumer/loader concern (P04).

## Upstream mapping: panics and shape constraints stay outside

Admitted upstream (P03) sits behind this contract. Its constraints
are checked **before** the call, in validate/plan, and surface as
our typed errors or as planner padding — never as an upstream panic
reaching the consumer. `catch_unwind` is not the mechanism (it does
not exist under `panic = abort`); prevalidation is.

- **Quintrit (E02).** Shape errors panic upstream; rows must be a
  multiple of 32 (AVX2) or 64 (AVX-512/batch); output is `f32`;
  the non-wide LUT path saturates and is forbidden by planner
  policy, not merely unused. Mapping: planner pads `M` with zero
  rows to the tile multiple (padding cost counted in prepare/kernel
  accounting, padded outputs discarded) or selects another variant;
  shapes where padding would breach a resource limit return
  `UnsupportedShape`. `K` beyond the f32 bound above selects an
  `i64` variant or errors; it is never run through the `f32` path
  hoping for the best. Group scales are not in the qualified path:
  a group-scaled request on this backend is
  `UnsupportedScaleLayout` until a scaled variant is qualified.
- **BitNet (E03).** `K` must be a multiple of 128; whole-tensor
  weight scale plus per-column activation scale/sum; kernel returns
  `sum(code * x)` in `f32` and the caller subtracts `sum(x)`.
  Mapping: planner pads `K` with zero activations and zero weights
  to a multiple of 128 (zero padding does not change the exact sum
  or `sum(x)`); the subtraction and scale application happen in our
  epilogue, subtraction in `i64` after checked `f32 -> i64`
  conversion under the f32 bound. Per-row/group weight scales on
  this backend are `UnsupportedScaleLayout`, not an approximation
  by the whole-tensor scale.
- Any upstream panic that nevertheless occurs is a defect in our
  prevalidation, reported as `WorkerFailure` at most; it is never
  documented behaviour and never a consumer-facing error category of
  its own.

## Negative cases (acceptance)

Each of these must produce the named typed error, with no panic, no
partial output presented as valid, and no silent correction:

1. Weight value `2` in a ternary matrix; `-3` in a pentary matrix →
   `InvalidWeight`.
2. Packed ternary byte `243`; pentary byte `125` → `InvalidCode`.
3. `X` slice one element short of `B * K` → `LengthMismatch`.
4. `X[B, K1]` with `W[M, K2]`, `K1 != K2` → `InnerDimensionMismatch`.
5. Shape with `rows * cols` overflowing `usize` → `ShapeOverflow`,
   before allocation.
6. Scale `0.0`, `-1.0`, `NaN`, `+inf` → `InvalidScale`; scale count
   off by one for the declared form → `LengthMismatch`.
7. Group size `G = 0` → `InvalidScale` (malformed scale metadata).
8. `K` beyond the f32 bound with only an `f32` variant available →
   `UnsupportedShape`/`Overflow`, never an inexact `Ok`.
9. Prepared bytes or scratch above the consumer limit →
   `ResourceLimit`, before allocation.
10. Unknown prepared-format version → typed format error, never a
    guessed decode.
11. Cancellation mid-execute → `Cancelled`, output invalid.
12. Zero shapes done right: `B = 0`, `M = 0` → empty `Ok`;
    `K = 0` → exact zeros `Ok`; inconsistent zero shapes (length or
    `K` disagreement) → the same errors as nonzero shapes.

Checked size/overflow proofs are in Accumulation above: term bound,
`i64` fit, `i32` tile bound, `f32` transport bound, and checked
arithmetic for every derived size.

## P09 cross-check

P09 was registered provisional on this contract. Checked
2026-12-20 against the drafted P08:

- P09 primary shapes S1–S8 all satisfy both candidates' tile rules
  (M multiple of 64, K multiple of 128), so no padding enters the
  primary comparison; padding, where a secondary/exactness shape
  needs it, is planner behaviour under this contract and its cost
  belongs to the pack/prepare phases P09 already separates.
- P09 unit-scale fixtures are the unit-scale form above; group
  scales and pentary remain separate workloads needing their own
  registration, exactly as P09 states.
- P09 exactness gate (oracle equality before timing, non-wide LUT
  fenced, sentinel checks) is the contract's exactness guarantee
  applied to timed configurations. P09's f32 condition
  (`|result| < 2^24`) is consistent with, and for the registered
  shapes stricter than needed under, the contract bound
  (`K <= 131_072` ternary; largest registered K is 11008).
- Strides (dense row-major only), aliasing (output exclusive, no
  in-place), and output validity (invalid on error) are now frozen
  by this document; P09 harnesses already operate that way, so no
  shape, seed, statistic, or accounting rule in P09 changes. The
  P09 dependency note is updated in the same change that lands this
  document, recording the check; the registration itself stands
  unamended.

## What this contract does not promise

- Performance, on any hardware. Lab claims remain BLOCKED until
  verified hosts are measured under P09 with owner authorization.
- Model quality. Exact arithmetic says nothing about whether ternary
  or pentary quantization of a real model is good; that needs an
  admitted model and an owner-approved metric (P07).
- API stability. Until E04 and a named first consumer (P04 Q1), this
  is a specification under planning, `publish = false`, no semver
  promise to anyone.
- Byte compatibility with Quintrit, BitNet I2_S, GGUF TQ1_0/TQ2_0, or
  any disk format.
- Sparse execution, adaptive formats, GPU/AMX/ARM, training, or
  serving (P04 non-goals).
- That any component will be built by us rather than adopted or
  contributed upstream (E04), or that the project continues at all.

## Acceptance check

- Shapes, strides, dtype, group scales, accumulation, zero-length
  policy, bounds, aliasing, `Result`, memory limits, output
  validity: specified above, against P04's fence and P06's error and
  visibility conventions (proposed until canon approved; no Rust
  PASS claimed, PAQ-12 deferred).
- Negative cases and checked size/overflow proofs: included.
- P09 dependency: checked, recorded above and in P09; no protocol
  amendment required.
