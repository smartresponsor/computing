# P10 Scalar oracle & reference harness design

Status: drafted 2026-12-20 (America/Chicago). Planning only. Package
P10, milestone M1, task RUST-5, depends P08 and P09. This document
designs how any future kernel, adopted upstream path, or benchmark
wrapper is checked for exactness against the P08 contract. It
authorizes no code, no benchmark run, no lab access, and no change to
the P07 preliminary recommendation (owner decision pending; the
external review of P07 is an external check only). E04 and every
other E-package beyond the recorded E01/E02-Quintrit/E03-BitNet
extensions remain `HOLD_OWNER_GO`.

Inputs: P08 numerical API contract (the semantics being verified),
P09 benchmark protocol (the exactness gate this plan feeds), the E01
oracle crate and `tests/oracle.rs` (12 tests: exhaustive ternary and
pentary codecs, validation, exact GEMV/GEMM, empty shapes, an
independent naive-oracle comparison), and the E02/E03 receipts
(Quintrit's saturating non-wide LUT path; BitNet's exact AVX2 path
with its `sum(x)` correction).

## Principle: unknown does not equal PASS

Acceptance for this package is one sentence: **unknown does not
equal PASS; plan only.** It applies to every verdict this harness
will ever emit:

- `PASS` — the check ran, on the stated inputs, shapes, path, and
  thread count, and every output element matched the oracle exactly.
- `FAIL` — the check ran and something mismatched, panicked, wrote
  out of bounds, or returned an inexact `Ok`.
- `BLOCKED` — the check could not run because a named prerequisite
  is missing (host, toolchain, admitted weights, owner permission).
- `UNKNOWN` — the check was not run, was skipped, timed out, or its
  evidence is incomplete.

`BLOCKED` and `UNKNOWN` are never rounded up to `PASS`, never
averaged into a pass rate that hides them, and never omitted from a
receipt. A candidate with nine `PASS` rows and one `UNKNOWN` row is
not "mostly verified"; it is verified on nine rows and unverified on
one, and any claim is scoped to the nine.

There is no tolerance anywhere in the exact core. P08 guarantees
element-for-element equality with the oracle on `Ok`; this plan
checks exactly that. Approximate comparisons belong to model-quality
work (P18), not here, and a quality metric can never rescue an
exactness `FAIL`.

## The oracle stack: three independent computations

One oracle can have a bug that every candidate then "matches" or
"fails" against. The design therefore keeps three computations of
`Y[B,M] = X[B,K] · W[M,K]^T` that share no code path:

1. **Rust i64 oracle (E01, exists).** The `computing-oracle` crate:
   validated ternary/pentary weights, checked `i64` accumulation,
   typed errors, `unsafe` forbidden, zero dependencies. This is the
   semantic reference named by P08.
2. **Python arbitrary-precision reference (to build, planning
   only).** Plain Python integers (unbounded) over nested lists,
   written directly from the P08 formula, not translated from the
   Rust code. Because Python ints cannot overflow, this reference
   also audits the P08 bound proofs: any `i64` result it produces
   outside the proven `128*K` / `256*K` envelope is a contract bug,
   not a rounding difference.
3. **NumPy vectorized cross-check (to build, planning only).**
   `int64` matmul over the same logical arrays, used only where the
   P08 bound proves `int64` cannot overflow, with the bound asserted
   before the call. NumPy is a speed convenience for large shapes,
   never the authority: where NumPy and the Python reference
   disagree, the Python reference wins and the disagreement is
   recorded as a harness defect. No float dtype is ever used for the
   exact core; a float appearing in the exact path is itself a
   `FAIL` of the harness.

Independence rules: the three implementations are written from the
contract text, share no transcoding code with any candidate, and
consume the same logical input arrays (P09: generated once, seeded,
SHA-256 hashed). Candidate-specific packing is the candidate
adapter's job; the oracle never sees a packed format, so a packing
bug cannot cancel out on both sides.

The oracle stack verifies itself before it verifies anyone else:
the golden vectors below must reproduce in all three computations,
and the E01 test suite (exhaustive codecs, validation, empty
shapes) must pass unchanged. A change to any oracle implementation
re-runs the golden vectors and records the oracle version/SHA in
every receipt that cites it (P09 evidence schema already carries
`oracle SHA`).

## Golden vectors

Fixed inputs with hand-checkable outputs. Every implementation of
the operation — oracle, candidate, wrapper — must reproduce these
exactly before any larger test is meaningful. All values below were
computed independently of the E01 crate and cross-checked against
its existing tests where they overlap (G1, G2).

### G1 — ternary GEMV (E01 test, kept)

```text
B=1, M=2, K=4
X = [10, -20, 30, 127]
W = [[1, -1, 0, 1], [-1, -1, 1, 0]]
Y = [157, 40]
```

### G2 — pentary extremes (E01 test, kept)

```text
B=1, M=1, K=4
X = [-128, 127, -1, 1]
W = [[-2, 2, 2, -2]]
Y = [506]        # 256 + 254 - 2 - 2; the -128 * -2 = 256 corner
```

### G3 — batched ternary with -128

```text
B=2, M=2, K=3
X = [[-128, 127, 0], [5, -6, 7]]
W = [[1, -1, 1], [0, 1, -1]]
Y = [[-255, 127], [18, -13]]
```

### G4 — group scales are an epilogue, partials stay exact

```text
B=1, M=1, K=6, group size G=3, pentary
X = [10, -20, 30, -128, 127, 1]
W = [[2, -1, 0, 1, 2, -2]]
exact partials P = [40, 124]              # per group, i64, no rounding
act_scale = 0.5, weight_scales = [0.25, 1.5]
scaled = 0.5 * (0.25*40 + 1.5*124) = 98.0
```

The exactness check applies to `P`; the scaled value is checked for
reproducibility under the P08 order (ascending groups, `f64`), not
for exactness. Scales in golden vectors are chosen exactly
representable in binary so the expected scaled value is unambiguous.

### G5 — saturation regression (the E02 failure mode)

```text
B=1, M=1, K=640, ternary
X = [127] * 640,  W = [[1] * 640]     -> Y = [81280]
X = [-128] * 640, W = [[-1] * 640]    -> Y = [81920]
B=1, M=1, K=320, pentary
X = [-128] * 320, W = [[-2] * 320]    -> Y = [81920]
```

81280 is the value Quintrit's non-wide LUT path got wrong in E02
(it returned 48768). Any path returning 48768 — or anything other
than 81280 — on the first row is `FAIL`, and the path is fenced
from timing exactly as P09 requires. Constant-extreme inputs are
exactness-only fixtures (P09), never timing inputs.

### G6 — shape tails, no tile multiple anywhere

```text
B=3, M=5, K=7, ternary
X = [[-127, -98, -69, -40, -11, 18, 47],
     [-110, -81, -52, -23, 6, 35, 64],
     [-93, -64, -35, -6, 23, 52, 81]]
W = [[1, 0, -1, 1, -1, 0, 1],
     [0, 1, 1, -1, 0, -1, 1],
     [-1, 1, 0, 0, 1, -1, -1],
     [1, -1, 1, 0, -1, 1, 0],
     [0, -1, -1, 1, 1, 0, -1]]
Y = [[-40, -98, -47, -69, 69],
     [-23, -81, -64, -52, 52],
     [-6, -64, -81, -35, 35]]
```

`B`, `M`, and `K` are all non-multiples of every known tile (32/64
Quintrit rows, 128 BitNet K), so padding, remainder handling, and
output bounds are all exercised. Sentinel values around the output
buffer must survive untouched (P09 gate item 4).

### G7 — pentary tail with mixed signs

```text
B=1, M=2, K=10, pentary
X = [-128, 127, -64, 63, -1, 0, 1, 32, -32, 100]
W = [[2, -2, 1, -1, 0, 2, -2, 1, -1, 2],
     [-1, 1, 2, -2, 2, 0, -1, 1, -2, 0]]
Y = [-375, 94]
```

### G8 — empty shapes (P08 zero-length policy)

```text
B=0, M=2, K=3  -> Y empty, Ok
B=1, M=0, K=3  -> Y empty, Ok
B=2, M=3, K=0  -> Y = [0, 0, 0, 0, 0, 0], Ok
```

Inconsistent zero shapes (length or `K` disagreement) are the same
typed errors as nonzero shapes; validation is never skipped because
a dimension is zero.

Golden vectors are versioned with this document. Changing an
expected value requires showing the old value was wrong against the
P08 formula, in the same change, never silently.

## Exhaustive small cases

Where the input space is small enough to enumerate, sampling is not
accepted as a substitute:

- **Codecs (done in E01, kept):** all 243 ternary codes and all 125
  pentary codes round-trip; every byte 243..=255 (ternary) and
  125..=255 (pentary) is `InvalidCode`; digit order is
  least-significant-first.
- **K=1:** all 256 activation values against every ternary weight
  (3) and every pentary weight (5). This pins the `-128` corner and
  sign handling with no accumulation to hide behind.
- **Weight tuples:** every ternary tuple for K<=5 (243) and every
  pentary tuple for K<=3 (125), against a corner activation set
  `{-128, -127, -1, 0, 1, 126, 127}` per position on a rotating
  schedule, plus all-`-128` and all-`127` rows.
- **Validation:** every weight value outside the kind's set that
  `i8` can hold is rejected (`InvalidWeight`); the P08 negative
  cases each produce their named typed error with no panic and no
  partial output presented as valid.

Exhaustive cases run against the oracle stack itself and against
every candidate path that claims the corresponding shape; a path
that cannot run a shape reports `UNKNOWN`/`BLOCKED` for it (or the
planner pads it, and the padded run is what gets checked), never a
silent skip.

## Edge-case matrix

Each row names the hazard, the fixture, and the expected verdict.
Rows are checked per candidate path and per thread count that will
be timed or shipped.

| Hazard | Fixture | Expected |
|---|---|---|
| `-128` activation | G2, G3, G5, K=1 exhaustive | exact, no clipping to -127 |
| Saturation (narrow accumulator/LUT) | G5; all-127 and all-`-128` at K=640, 4096, 11008 | exact or path fenced; 48768-style result is `FAIL` |
| Accumulation overflow | bound proof (P08) + largest feasible K at extreme constants | exact `i64`; `Overflow` only as typed error, never wrap |
| f32 transport bound | K=131072 ternary / 65536 pentary (exact) and K+1 (must not use f32 path) | exact at bound; typed error or i64 variant beyond |
| i32 tile bound | tile lengths at/over 16_777_215 ternary, 8_388_607 pentary (proof + unit-level tile test, not giant allocations) | widening before bound; no saturating intermediate |
| Shape tails | B/M/K around 31/32/33, 63/64/65, 127/128/129; G6, G7 | exact, sentinels intact, padded outputs discarded |
| Empty shapes | G8 plus inconsistent-zero negatives | `Ok` empty/zeros; typed errors for inconsistency |
| Zero weights / zero activations | all-zero W, all-zero X, 90% zeros (E02/E03 densities) | exact zeros where the sum is zero; no density shortcut changes results |
| Scales | unit, whole-tensor, per-row, group with short last group; G4 | exact partials; scaled reproducible in P08 order |
| Invalid scales | 0, -1, NaN, +inf, count off by one, G=0 | `InvalidScale` / `LengthMismatch`, before prepare |
| Upstream constraints | Quintrit M not multiple of 32/64; BitNet K not multiple of 128 | planner pads or typed `UnsupportedShape`; upstream panic never reaches consumer |
| BitNet correction | shapes where `sum(x)` is large positive/negative | subtraction in `i64` after checked conversion; exact |
| Threading | same fixture at 1, 2, 4, and max plan threads | bit-identical Y at every count |
| Prepare reuse | same prepared W, many X; interleaved shapes | identical results; no state leaks between calls |
| Cancellation / worker failure | cancel between tiles (when executor exists) | `Cancelled`/`WorkerFailure`, output invalid, never partial `Ok` |

Fixtures too large to allocate for a bound row (the i32 tile bound)
are verified by the P08 proof plus a unit test at the tile boundary
logic, and the receipt says so; claiming a run that did not happen
is a harness `FAIL`.

## Property and differential testing

Beyond fixed fixtures, generated cases check relations that must
hold for every input, which catches whole bug classes a fixture
list misses:

- **Differential vs oracle:** seeded random X/W (full int8 range,
  P09 seeds and densities) at preregistered and tail shapes;
  candidate output equals oracle output element-for-element, output
  hash recorded.
- **K-permutation invariance:** permuting K positions in X and W
  jointly leaves Y unchanged.
- **Sign symmetry:** negating X negates Y; negating W negates Y;
  negating both leaves Y unchanged. (Weights stay in-alphabet;
  `-128` negates only on the weight side, which is exactly why the
  corner matters.)
- **Split-K additivity:** Y over K equals Y over K1 plus Y over K2
  for any split, including splits at tile and group boundaries;
  group partials sum to the ungrouped exact result.
- **Batch independence:** each row of a batched result equals the
  same row computed at B=1; a per-token repeat and a true batched
  kernel must agree exactly (they differ in speed, never in Y).
- **Padding neutrality:** zero-padding M or K to a tile multiple
  changes nothing in the unpadded outputs.
- **Codec agreement:** pack → unpack → kernel equals unpacked
  kernel (E01 pattern), for every codec a prepared format uses.
- **Determinism:** repeated runs, thread counts, and prepare/reuse
  cycles produce bit-identical Y.

Generated cases record seed, generator, shape, density, and input
hash (P09), so any failure is reproducible from the receipt alone.
A property failure is shrunk to a minimal counterexample (smallest
B/M/K, then sparsest inputs) before it is reported, and the shrunk
case joins the golden/edge set so the bug class stays fenced.

## Benchmark wrapper design

The wrapper is the only sanctioned way to time a candidate, so that
exactness cannot be skipped for speed (P09 correctness gate). It is
designed here, built only under a future owner GO:

1. **Inputs in, once.** The wrapper receives logical X/W, shape,
   density, seed, and input hash from the P09 fixture generator. It
   hands each candidate adapter the same logical arrays; adapters
   transcode to candidate format inside the pack/prepare phases P09
   accounts separately.
2. **Exactness before timing.** For the exact configuration to be
   timed (shape, density, thread count, path), the wrapper runs
   the candidate once, compares every element against the oracle,
   checks output sentinels, and records output hash and verdict.
   Timing starts only on `PASS`. Any mismatch invalidates the whole
   run for that candidate (P09); there is no timing of a wrong
   kernel, not even "for reference".
3. **Path identity.** The receipt states which kernel path ran and
   how that was verified (dispatch query, symbol, or disassembly),
   so a fenced path (Quintrit non-wide LUT) cannot be timed by
   accident or by silent fallback. An unverifiable path is
   `UNKNOWN`, and `UNKNOWN` is not timed for decisions.
4. **Phase accounting.** Pack/transcode, prepare, kernel, epilogue,
   end-to-end warm, and cold are timed and reported separately
   (P09 denominators stay distinct; exactness work itself is never
   inside a timed phase).
5. **Evidence out.** One machine-readable record per run in the P09
   schema, including oracle SHA, candidate pin, verdict per check,
   and every `FAIL`/`BLOCKED`/`UNKNOWN` row — retained, not
   filtered (P09 anti-cherry-picking).

## Failure criteria and what happens on mismatch

A candidate path **fails verification** when any of these occurs on
a checked configuration:

- one output element differs from the oracle, for any reason,
  including saturation, wrap, rounding, or a dropped tail;
- an inexact result is returned as `Ok`, or an exact result is
  refused without the typed error P08 prescribes;
- a panic, out-of-bounds write (sentinel damage), or upstream
  constraint reaches the consumer instead of planner padding or a
  typed error;
- results differ across thread counts, repeats, or prepare/reuse;
- the path that ran cannot be identified, or is a fenced path.

On mismatch: timing for that candidate stops, the run is recorded
as invalid with the minimal counterexample, and the defect is
classified before any re-run — candidate bug, adapter/transcoding
bug, oracle bug (proven against the Python reference and the P08
formula), or contract ambiguity (P08 amended first, then re-check).
Re-running until it passes, widening a tolerance, or dropping the
shape/seed are all prohibited; the corrected configuration is a new
configuration and is verified from the golden vectors up.

## Relation to P09

P09's correctness gate is this plan applied to timed
configurations: oracle equality before timing, fenced silent-
failure modes, f32 bound checked in advance, sentinel checks, one
mismatch invalidates the run. P10 supplies the oracle stack, golden
vectors, edge matrix, and verdict vocabulary that gate cites; P09
supplies shapes S1–S8, seeds, densities, and accounting. Neither
document authorizes a run: Gold 6130 measurements still need the
owner's P07 decision, separate permission, server access, and the
Rust-toolchain-vs-prebuilt-binary choice.

## Acceptance check

- Independent Python/NumPy and Rust i64 verification: designed
  above, with independence and authority rules; the Rust oracle
  exists (E01), the Python/NumPy references are planned, not built.
- Golden vectors: G1–G8 with concrete inputs/outputs, including
  the E02 saturation regression and group-scale partials.
- Exhaustive small matrices and edge cases: codec, K=1, weight
  tuples, validation, and the edge matrix (tails, bounds, scales,
  threading, upstream constraints).
- Benchmark wrapper and failure criteria: designed above, wired to
  the P09 gate and evidence schema.
- Unknown does not equal PASS; plan only: verdict vocabulary fixed
  at the top; no code, runs, or lab access authorized by this
  document, and P07 remains unconfirmed.
