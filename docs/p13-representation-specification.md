# P13 Representation specification

Status: drafted 2026-12-20 (America/Chicago). Planning only. This
specification defines how discrete ternary/pentary weights and their
scale metadata are represented in memory. It does not authorize a
kernel, a backend integration, measurements, or a disk format, and it
does not decide the P07 adopt/extend/build/stop recommendation.

Inputs: P08 numerical API contract (shapes, scales, prepared-format
versioning, memory accounting), P12 quantization specification
(alphabets, declared scale forms, no defaults), and the E01 codec in
`src/codec.rs` (digit order and invalid-code ranges). The bounded
Quintrit prototype merged in PR #16 is an existing fact in `master`;
this specification neither modifies it nor treats its internal layout
as the canonical Computing representation. PR #22 and #24 added opaque
backend-specific prepared bytes and finite groups, not canonical P13
serialization, scale metadata or import/export. The E01 codecs cover
one digit group at a time, not a full versioned row-wise tensor format.

## Scope and terms

- A **logical tensor** is `W[M, K]`, dense and row-major, whose
  elements are discrete weights `q` plus declared scale metadata
  (P12). Quantization loss has already happened before this layer;
  packing and unpacking here are lossless.
- A **prepared representation** is a versioned in-memory encoding of
  one logical tensor, produced by `prepare` and consumed by a plan.
  It is not a file format. Serialization, if ever admitted, needs its
  own versioned specification (P08); GGUF/TQ/I2_S compatibility stays
  a consumer/loader concern.
- **Canonical** means exactly one byte sequence encodes a given
  logical tensor under a given format version, scale form, and
  declared parameters. Non-canonical encodings are rejected, not
  normalized silently, because silent normalization hides producer
  bugs and makes receipts irreproducible.
- Every prepared value carries: format version identifier, weight
  kind (ternary or pentary), `M`, `K`, scale form and group size `G`
  where applicable, quantization method declaration reference (P12),
  section lengths, and alignment actually used. Unknown versions or
  kinds are rejected, never guessed (P08).

## Candidate representations compared

Four families were compared for the dense first milestone. Costs are
pure payload bits per weight before metadata, alignment, and tails;
the memory formulas below are the accounting that counts.

| Family | Ternary payload | Pentary payload | Tails | Assessment |
|---|---:|---:|---|---|
| Dense base-3 / base-5 (E01 codec) | 8/5 = 1.6 | 8/3 ≈ 2.667 | pad digits in last byte of each row | Densest simple form; exact inverse; invalid codes detectable. **Canonical v1.** |
| Bitplanes | 2 (positive plane + negative plane) | 3 (sign + two magnitude planes, one state unused) | pad bits | Simple SIMD masks, but 25% larger than base-3 for ternary and wastes a state for pentary. Admissible only as a named backend variant, counted in prepared bytes. |
| Bitmap + nonzero codes | 1 + density bits (bitmap + one sign bit per nonzero) | 1 + 2·density bits | pad bits and codes | Wins on payload only below ~60% nonzero density for ternary; random access and exactness bookkeeping get harder. Deferred: no real density distribution is admitted yet (P01/P03). |
| Block-sparse | block bitmap/index + dense codes inside kept blocks | same with base-5 codes | partial blocks | Only justified by a measured block-density distribution from an admitted model. Deferred with bitmap forms; not part of v1. |

Decision for this specification: **dense base-3 (ternary) and dense
base-5 (pentary), packed independently per row, are the canonical
v1 representations.** Bitplane, bitmap, block-sparse, planar, and
upstream-native layouts may exist only as separately versioned
prepared variants chosen by the planner, with their conversion cost
and bytes reported under P08/P09 accounting. They are never
interchangeable encodings of v1, and bytes are never copied between
formats (P12 decode/re-encode rule).

## Canonical v1 layout

Format identifiers (logical names; the in-memory tag encoding is an
implementation detail, the identity is not):

- `computing.ternary.base3.rowwise.v1`
- `computing.pentary.base5.rowwise.v1`

### Weight payload

- Rows are stored consecutively, row `m = 0` first. Each row is
  packed independently: a row never shares a byte with the next row,
  so any row can be validated, replaced, or handed to a backend
  without decoding neighbours, and row tails are unambiguous.
- Ternary: five weights per byte, base 3. Digit `d = q + 1`
  (`-1 -> 0`, `0 -> 1`, `1 -> 2`). Byte code is
  `sum(d_i * 3^i)` for `i = 0..5`; the first weight in the group is
  the least significant digit (E01 codec contract). Valid codes are
  `0..=242`; codes `243..=255` are invalid.
- Pentary: three weights per byte, base 5. Digit `d = q + 2`
  (`-2 -> 0`, `-1 -> 1`, `0 -> 2`, `1 -> 3`, `2 -> 4`). Byte code is
  `sum(d_i * 5^i)` for `i = 0..3`; first weight is the least
  significant digit. Valid codes are `0..=124`; codes `125..=255`
  are invalid. All 125 base-5 tuples are valid and each has exactly
  one code (P13 acceptance).
- Row payload length is `ceil(K / 5)` bytes (ternary) or
  `ceil(K / 3)` bytes (pentary); for `K = 0` it is zero bytes. Total
  payload is `M` times the row length. There is no length prefix
  inside the payload; lengths come from the descriptor and are
  checked against the actual section length exactly.

### Tails and partial blocks

- If `K` is not a multiple of the group size (5 or 3), the last
  byte of the row contains the remaining real weights in its low
  digits and **zero-weight padding digits** above them: digit `1`
  for ternary, digit `2` for pentary. This makes the tail byte
  canonical: one logical row has one encoding.
- A decoder must validate tail digits: a tail byte whose padding
  digits are not exactly the zero-weight digit is non-canonical and
  rejected with a typed format error, even if the byte code itself
  is in the valid range. Padding weights never contribute to any
  sum (they multiply implicit zero activations; P08 canonical
  tails), and padded outputs are discarded.
- The same rule covers planner padding to backend tile multiples
  (Quintrit `M` multiple of 32/64, BitNet `K` multiple of 128):
  padded rows/columns are zero weights, are counted in prepared
  bytes, and are recorded in the plan, not hidden inside the
  canonical payload. Canonical payload length always derives from
  logical `M` and `K`, never from a padded shape.

### Scale section

Scales are a separate section, never interleaved into payload bytes
and never folded into packed weights (P08). Order is row-major over
the declared form:

- Unit scales: no scale section (zero entries).
- Whole-tensor: one entry, present only when `M > 0` and `K > 0`.
- Per-row: `M` entries when `K > 0`, entry `m` for row `m`; zero
  entries when `M = 0` or `K = 0`.
- Group scales: `M * ceil(K / G)` entries for declared `G >= 1`,
  ordered by `(m, g)` ascending; zero entries when `M = 0` or
  `K = 0`. The last group may be short; it still has exactly one
  scale and is not padded semantically (P08).
- Canonical scale storage is `f64` per entry (8 bytes), matching
  the P08 contract boundary. A variant may store `f32` scales
  (4 bytes) only when every stored value widens to exactly the
  declared `f64` scale; otherwise the variant cannot represent the
  tensor and must not approximate it. The storage width is part of
  the variant identity and of prepared-byte accounting.
- Every scale must be finite and strictly positive; zero, negative,
  NaN, and infinite scales are `InvalidScale` at validation, before
  prepare (P08/P12). Scale count must match the declared form
  exactly; mismatch is `LengthMismatch`, never broadcast.

### Descriptor and metadata

The descriptor is logical metadata, not a serialized header. It
records at minimum: format identifier, weight kind, `M`, `K`, scale
form, `G` (absent for unit/whole/per-row forms), scale storage
width, quantization method declaration (P12: method and parameters,
or an explicit reference to where they are recorded), payload byte
length, scale entry count, alignment used per section, and any
planner padding applied beyond the logical shape. A tensor whose
method declaration is missing is malformed (P12), however valid its
bytes look.

For memory accounting the descriptor counts at its actual in-memory
size as reported by `prepare`; specifications and receipts must not
assume it is free or fold it into "pure packing" arithmetic.

### Alignment

- Canonical payload section starts at 64-byte alignment inside the
  prepared allocation; scale section at 8-byte alignment (`f64`) or
  4-byte (`f32` variant). Rows inside the payload are **not**
  individually aligned in v1; row stride equals row payload length.
  This keeps small-`K` tensors compact and makes the formula below
  exact.
- A backend variant may align or pad rows (for example to a 64-byte
  row stride) only as a named variant whose row stride, padding
  bytes, and conversion cost are reported. The consumer is never
  required to over-align a borrowed input slice (P08).
- Alignment padding bytes are zero-filled and counted in prepared
  bytes. Their content is not data and must not be read as weights
  or scales.

## Memory formulas

All sizes use checked arithmetic; overflow is a typed
`ShapeOverflow`/resource-limit error before allocation (P08). Let
`align_up(x, a)` be the smallest multiple of `a` that is `>= x`.

```text
row_bytes_ternary = ceil(K / 5)
row_bytes_pentary = ceil(K / 3)
payload_bytes     = M * row_bytes

scale_entries = 0                                  (unit)
              = 1 if M > 0 and K > 0 else 0        (whole-tensor)
              = M if K > 0 else 0                  (per-row)
              = M * ceil(K / G)                    (group, G >= 1;
                                                    0 when M or K is 0)
scale_bytes   = scale_entries * (8 for f64, 4 for f32 variant)

prepared_bytes = descriptor_bytes
               + align_up(payload_bytes, 64)
               + align_up(scale_bytes, 8)
               + aux_bytes            (LUTs, bitmaps, planner padding;
                                       0 for canonical v1)
```

Notes that keep the formula honest:

- `align_up` terms include the padding; a receipt that reports
  `payload_bytes` alone is reporting pure packing, not memory
  (P08/P09). The 1.6 vs 2 bits/weight comparison is pure packing
  arithmetic: 20% smaller before metadata, and the real saving is
  whatever this formula gives for the declared shape and scale form.
- Group scales can dominate: at `M = K = 4096`, ternary payload is
  `4096 * 820 = 3,358,720` bytes, while group scales at `G = 128`
  are `4096 * 32 * 8 = 1,048,576` bytes in `f64` (half in the `f32`
  variant). Scale granularity is a memory decision, not a footnote.
- Pentary payload at the same shape is `4096 * 1366 = 5,595,136`
  bytes; a 2-bit format (BitNet I2_S) is `4,194,304` bytes before
  its whole-tensor scale. Pentary is denser than nothing and
  sparser than ternary; its case rests on quality evidence that
  does not exist yet (P01 C10, P12).
- Scratch/workspace is plan memory, reported separately (P08), and
  never merged into prepared bytes.

## Validation

Validation happens before prepare/execute and fails closed with
typed errors. Order is deterministic so receipts are reproducible:

1. Descriptor: known format identifier and weight kind; `M`, `K`,
   scale form, and `G` internally consistent (`G >= 1` for group
   form); method declaration present.
2. Lengths: payload section length equals the formula exactly;
   scale entry count equals the declared form exactly. Short or
   long sections are `LengthMismatch`; no truncation, no broadcast.
3. Scales: every entry finite and strictly positive.
4. Payload codes: every byte in range (`<= 242` ternary,
   `<= 124` pentary); first offending index reported.
5. Canonical tails: padding digits in each row's last byte are
   exactly the zero-weight digit.

A representation that fails any step produces no prepared value and
no partial result. "Mostly valid" payloads are invalid.

## Worked byte examples

Computed from the digit rules above; a conforming encoder/decoder
reproduces them exactly.

| Case | Weights | Digits | Byte |
|---|---|---|---:|
| Ternary full group | `[1, 0, -1, 1, 0]` | `[2, 1, 0, 2, 1]` | `2 + 3 + 0 + 54 + 81 = 140` (`0x8C`) |
| Ternary all zero | `[0, 0, 0, 0, 0]` | `[1, 1, 1, 1, 1]` | `121` (`0x79`) |
| Ternary extremes | `[1, 1, 1, 1, 1]` / `[-1, -1, -1, -1, -1]` | `[2]*5` / `[0]*5` | `242` / `0` |
| Ternary tail, `K = 7` row `[1, -1, 0, 1, 1, -1, 0]` | bytes `[227, 120]` | `[2,0,1,2,2]`, `[0,1,1,1,1]` | second byte: real `[-1, 0]` plus three zero pads |
| Pentary full group | `[-2, -1, 0]` | `[0, 1, 2]` | `0 + 5 + 50 = 55` |
| Pentary full group | `[2, 1, -2]` | `[4, 3, 0]` | `4 + 15 + 0 = 19` |
| Pentary all zero | `[0, 0, 0]` | `[2, 2, 2]` | `62` |
| Pentary tail, `K = 4` row `[2, -2, 1, -1]` | bytes `[19, 61]` | `[4,3,0]`, `[1,2,2]` | second byte: real `[-1]` plus two zero pads |
| Invalid codes | ternary `243..=255`, pentary `125..=255` | — | typed format error, first index reported |
| Non-canonical tail | `K = 6` ternary row whose second byte encodes `[0, 1, 0, 0, 0]` | padding digits not all `1` | rejected even though the code is `<= 242` |

## Relation to upstream formats

These are different versioned formats, not encodings of v1 (P08,
P12). Conversion is always decode to discrete values plus declared
scales, then re-encode; byte copying is never assumed.

- **Quintrit** (E02): also 5 trits/byte, but a different byte
  encoding (27 of 243 bytes coincide with base-3) and planar/blocked
  internal layouts; qualified paths carry no scales. A Quintrit
  prepared variant must declare its own format identifier, tile
  padding (`M` multiple of 32/64), and the forbidden saturating
  path stays forbidden (P08).
- **BitNet I2_S** (E03): 2 bits/weight, planar packing in
  128-blocks, `K` multiple of 128, whole-tensor scale, and the
  `sum(code * x) - sum(x)` correction in the exact epilogue.
  Denser than pentary, sparser than base-3; its scale form is the
  whole-tensor case above.
- **llama.cpp TQ1_0 / PTQ1_0** (P02, documentary): 5 trits/byte
  with block scales (per 256 / per 128 elements). Similar density
  to v1 ternary, different digit order, block structure, and scale
  dtype; importing is decode/re-encode with declared group size,
  not a reinterpretation of bytes.

## Versioning and limits

- Format identifiers are immutable once used in a receipt. Any
  change to digit order, tail rule, section order, scale order, or
  alignment rule is a new version; readers for old versions are
  kept and tested or the break is explicit (P08).
- No contract-level cap on `M`/`K` below checked-arithmetic overflow
  and consumer resource limits (P08). Practical limits are stated
  per plan and checked before allocation; exceeding one is
  `ResourceLimit`, never a wrapped size or a panic on
  consumer-controlled shapes.
- Prepared weights are immutable once produced; a different scale
  form, group size, alphabet, or variant is a different prepared
  value, produced by an explicit, reported conversion (requantization
  where P12 says so), never by mutating bytes in place.

## What this specification does not do

- It does not admit bitmap/block-sparse execution, a disk format, or
  any model or dataset (P03); density claims wait for admitted data.
- It does not authorize implementation, backend work, or
  measurements, and it does not confirm the P07 recommendation,
  which remains the owner's decision for later.
- Next backlog step: P14 kernel architecture design (scalar then
  SIMD, tiling, dispatch and unsafe boundaries), planning only.
