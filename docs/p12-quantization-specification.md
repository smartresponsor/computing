# P12 Quantization specification

Status: drafted 2026-12-20 (America/Chicago). Planning only. This
document defines the mathematics of turning real-valued weights and
activations into the discrete alphabets of the P08 contract. It
authorizes no code, no measurements, and no model use, and it does
not confirm the P07 preliminary recommendation (owner decision
later).

Inputs: P08 numerical API contract (scales, exactness boundary),
P01 claim register (C10 pentary hypothesis, C11 value bar), P03
IP register (all model weights unverified-excluded), E02/E03
receipts (Quintrit and BitNet format constraints).

## Three separate error budgets

Quantization is where accuracy is lost; packing and kernels are
not. Every claim and measurement must keep these apart:

1. **Quantization (lossy, this document).** Real weights/activations
   become discrete values plus scales. Error is introduced here and
   only here, before `prepare`.
2. **Packing (lossless).** Discrete ternary values pack 5 per byte
   (3^5 = 243 valid codes of 256), pentary 3 per byte (5^3 = 125).
   Packing and unpacking are exact bijections on valid codes;
   invalid codes are `InvalidCode` (P08), never repaired silently.
3. **Kernel (exact).** The integer core matches the E01 oracle
   element-for-element (P10). A kernel that is fast but inexact is
   disqualified, however good the quantization is.

The scaled epilogue (P08) is approximate real arithmetic applied
after exact accumulation; its rounding is a fourth, separately
reported term, not folded into any of the three above.

## Alphabets and dequantization

- Ternary: `q in {-1, 0, 1}`, level bound `L = 1`.
- Pentary: `q in {-2, -1, 0, 1, 2}`, level bound `L = 2`.
- Four-level alphabets are deferred until justified (backlog scope);
  nothing here admits them.
- Dequantized value: `w_hat = s * q`, where `s > 0` is the scale
  for the element's group (P08 scale forms: unit, whole-tensor,
  per-row, group of declared size `G`). Scales are `f64` at the
  contract boundary, finite and strictly positive; zero, negative,
  NaN, and infinite scales are `InvalidScale` before prepare.
- There are **no default scales and no default group size**. A
  quantized tensor without declared scale form, group size, and
  quantization method (below) is malformed metadata and is rejected,
  not interpreted by convention. This is the P12 acceptance rule:
  lossless packing separated from lossy quantization, no unknown
  scale defaults.

## Weight quantization rule

Given a real weight `w` and its group scale `s`:

```text
q = clamp(round_ties_away(w / s), -L, L)
```

- Rounding is to nearest, ties away from zero: `w/s = 0.5 -> 1`,
  `-0.5 -> -1`, `1.5 -> 2` (pentary). Decision thresholds are
  therefore at `(j + 0.5) * s` for integer `j`. The tie rule is part
  of the format: two quantizers that differ only on ties produce
  different tensors, so the rule is recorded in metadata and never
  left to a library default.
- Clamping is saturation by design, and it is counted: the
  quantizer reports how many elements clamped, per group and in
  total. A clamp rate that is not reported is treated as unknown,
  not as zero.
- Computation is in `f64` regardless of input dtype (`f32`/`f16`/
  `bf16` inputs widen exactly first). Subnormal inputs follow the
  same rule; they quantize to 0 for any scale larger than twice
  their magnitude, which is correct behaviour, not an error.
- NaN and infinite weights are errors, not values: quantization
  refuses the tensor with a typed error naming the first offending
  index. There is no "replace NaN with 0" mode.
- An all-zero group quantizes to all-zero `q` with scale recorded
  as exactly `1.0` (declared, canonical), so dequantization is
  exact and no division by a zero-derived scale ever occurs. A
  group whose chosen scale would be 0 for any other reason is an
  error, not a special case.

## Choosing the scale

The scale-selection method is a declared parameter, recorded with
its parameters in the tensor metadata. Admitted methods:

1. **Absmax (no clipping).** `s = max|w| / L` over the group.
   Nothing clamps; one outlier compresses every other element
   toward 0. Deterministic, data-free beyond the weights.
2. **MSE search.** `s` chosen from a declared candidate grid to
   minimize `sum (w - s*q(w,s))^2` over the group. The grid (range,
   step or count) is part of the method declaration; ties in MSE
   resolve to the larger scale, deterministically.
3. **Percentile clipping.** `s = P / L` where `P` is a declared
   percentile (e.g. 99.9) of `|w|` in the group; elements above
   `P` clamp and are counted. The percentile and the interpolation
   rule are declared parameters.
4. **Learned scales (QAT / fine-tuning)** are a consumer process,
   out of scope here: Computing receives the resulting discrete
   tensor and scales as data. Provenance of that process is
   recorded by the consumer; the contract only validates the
   result.

Scale granularity trades metadata bytes against error: whole-tensor
(one scale, BitNet I2_S form), per-row, or group size `G` (smaller
`G`, more scales, less error). The choice is declared per tensor;
P08 already fixes how each form is applied in the epilogue, and a
backend that cannot honour the declared form returns
`UnsupportedScaleLayout`, never an approximation by a coarser form.

## Activation quantization (int8)

Activations enter the contract as exact `i8` values (P08); how a
consumer produces them from reals is specified here so the error
is attributable:

- Symmetric quantization: `x_q = clamp(round_ties_away(x / s_x),
  -127, 127)`, dequantized `x_hat = s_x * x_q`. Zero maps to zero
  exactly. The `-128` code is admitted by the contract for exact
  inputs but is not produced by this quantizer, keeping the range
  symmetric; a consumer that needs `-128` declares a different,
  asymmetric mode explicitly, with its zero-point recorded.
- Scale forms: per-tensor or per-row (per token), matching P08.
  Per-element activation scales are not admitted.
- Static scales come from calibration (below); dynamic per-row
  scales are computed from the row itself at run time
  (`s_x = max|x| / 127`, absmax or a declared clipping rule), and
  their computation cost is accounted in the prepare/quantize phase
  under P09, never hidden inside kernel time.
- NaN/Inf activations are errors with the offending index, as for
  weights. Clamping is counted and reported per row/tensor.

## Calibration and data

- Weight-only methods (absmax, MSE, percentile on weights) need no
  calibration data; the weights themselves are the input.
- Activation calibration and any error-driven method need a
  representative dataset. Rules:
  - Calibration and evaluation sets are disjoint; evaluating on
    calibration data invalidates the quality claim.
  - Dataset identity is recorded: name/id, revision or hash, size,
    and license. Unlicensed or unidentified calibration data is
    excluded, same posture as P03 for weights.
  - **No real model is admitted yet.** P03 excludes all model
    weights as unverified; therefore no calibration against a real
    checkpoint, and no quality number for any real model, can be
    produced under current admissions. Synthetic data may exercise
    the machinery and the vector catalogue below; it proves
    nothing about model quality.
- Calibration output is data (scales and statistics), versioned
  with the tensor it belongs to; recalibration produces a new
  version, never a silent in-place change.

## Measuring quantization error

Report, per tensor and worst-layer, not only averages:

- Weight error: MSE and relative Frobenius error
  `||W - W_hat|| / ||W||`, max absolute error, clamp rate, and
  zero fraction of `q` (sparsity actually achieved, not hoped).
- Output error: against the float reference on the evaluation set,
  relative error of layer outputs, before any task metric.
- Task quality: only under an owner-approved metric and dataset.
  P01 C11 sets the bar (at most 1% quality degradation) but the
  metric is not yet preregistered; until the owner approves it, no
  "within 1%" claim exists, in either direction.
- Error attribution: quantization error, epilogue rounding, and
  (zero, by P10) kernel error are reported as separate lines. A
  single blended "accuracy" number is not acceptable evidence.

## Pentary status

Pentary is defined mathematically above and in P08/P10, and that is
all. P01 C10 (pentary beats ternary at equivalent quality) is an
untested hypothesis: no pentary model, no kernel, no quality data,
and none of the nine P02 candidates documents pentary. This
specification therefore claims no pentary quality advantage; the
extra level is a larger alphabet with a denser packing (125 of 256
codes), and whether that buys quality per byte or per millisecond
is exactly what a future admitted model plus an approved metric
would have to show. Kernel work on pentary before that evidence
exists would be building for a hypothesis (P07 lane rules).

## Format compatibility

Discrete values travel between formats only through dequantization
to `(q, scale form, method)` and re-encoding; byte-level copying
between formats is never assumed:

- **Quintrit** (E02): 5 trits/byte but a different byte encoding
  than the E01 base-3 codec (27 of 243 bytes coincide); qualified
  paths carry no scales. Import means decode to ternary values,
  attach declared scales, re-encode.
- **BitNet I2_S** (E03): 2 bits/weight, whole-tensor scale,
  `K` multiple of 128. Import preserves `q` exactly; the scale
  form stays whole-tensor unless requantized, which is a new lossy
  step and is recorded as one.
- **llama.cpp TQ1_0 / PTQ1_0** (P02, documentary): 5 trits/byte
  with block scales (scale per 256 / per 128 elements). Group size
  and scale dtype differ from a Computing tensor unless declared
  identically; conversion follows the same decode/re-encode rule.
- Changing group size, scale granularity, or alphabet (ternary to
  pentary or back) is requantization: lossy, versioned, and
  reported with fresh error numbers. It is never a "conversion"
  that preserves quality by assertion.

## Vector catalogue

Worked examples; a conforming quantizer reproduces them exactly.

| # | Case | Input | Parameters | Result |
|---|------|-------|-----------|--------|
| V1 | Ternary rounding | `w = [0.9, -0.4, 0.1, 2.3, -1.7]` | `s = 1.0`, `L = 1` | `q = [1, 0, 0, 1, -1]`, 1 clamped (2.3), MSE sum 2.36 |
| V2 | Ties away from zero | `w = [0.5, -0.5, 1.5, -1.5]` | `s = 1.0`, pentary `L = 2` | `q = [1, -1, 2, -2]` |
| V3 | Pentary thresholds | `w = [0.24, 0.26, 0.74, 0.76, 1.24, 1.26]` | `s = 0.5`, `L = 2` | `q = [0, 1, 1, 2, 2, 2]`, 1 clamped |
| V4 | Absmax scale | group `[0.9, -0.4, 0.1, 2.3]` | ternary, absmax | `s = 2.3`, `q = [0, 0, 0, 1]`, no clamping, MSE sum 0.98 |
| V5 | MSE scale beats absmax on its metric | same group | ternary, grid `{0.5, 1.0, 1.15, 2.3}` | best `s = 2.3` (MSE sum 0.98) vs `s = 1.0` (1.87); grid recorded |
| V6 | All-zero group | `[0.0, -0.0, 0.0]` | any method | `q = [0, 0, 0]`, `s = 1.0` canonical, error 0 |
| V7 | Activation symmetric | `x = [1.27, -0.635, 0.0, 3.0]` | `s_x = 0.01` | `x_q = [127, -64, 0, 127]`, 1 clamped, `-128` never produced |
| V8 | Negative cases | `w` contains NaN; scale `0.0`; scale `-1.0`; missing method metadata | — | typed error each; no tensor produced, no default substituted |

V5 is deliberately uncomfortable: on a 4-element group the MSE
winner is the absmax scale, and most of the group quantizes to
zero. That is the honest behaviour of ternary at coarse
granularity, and why granularity and method are declared and
measured rather than assumed.

## What this specification does not do

- It does not choose a default method, group size, or percentile
  for any consumer; those are declared per tensor.
- It does not admit any model, dataset, or checkpoint (P03), and
  produces no quality claim for ternary or pentary.
- It does not authorize implementation or measurements. The next
  backlog step, P13 representation specification, defines the
  packed formats and memory formulas that carry these discrete
  values and their scale metadata.
