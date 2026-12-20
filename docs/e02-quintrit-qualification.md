# E02 — Quintrit qualification receipt

Status: executed 2026-12-19 (America/Chicago) under owner GO
OD-2026-12-19-E02 (see `docs/owner-decisions.md`), which extends the
E01-only GO to package E02 for Quintrit only. E03 and all other
E-series packages remain HOLD_OWNER_GO. This receipt qualifies one
upstream against the E01 oracle on one non-lab host. It is not a
benchmark claim against any baseline, not a lab-hardware result, and
not a Rust PASS claim (PAQ-12 remains deferred).

## Upstream pin

- Repository: `velurex-labs/quintrit`, cloned and checked out at
  `7069d80c91de34178204a7baf1ee915bff62ef1c` (2026-12-17), the P02 pin.
  No Quintrit code was copied into this repository; the harness depends
  on the checkout by path.
- Crate qualified: `quintrit-core` 0.5.0 (workspace version), edition
  2024, `rust-version = "1.98"` (the manifest notes NEON dot-product
  intrinsics stabilized in 1.98). Only dependency: `rayon` 1.10
  (locked 1.12.0).
- License: Apache-2.0 (LICENSE) plus NOTICE. The NOTICE attributes
  ggml/llama.cpp-derived GGUF layouts and TQ1_0/TQ2_0 block layouts,
  BitNet I2_S layout, and Arm Optimized Routines material, mostly in
  `quintrit-format`, `quintrit-runtime`, `quintrit-bitnet`, and
  `quintrit-cuda`; adopting `quintrit-core` still carries the NOTICE
  obligation for the product as distributed. Transitive-license audit
  remains P03.
- Maturity at pin: repository created 2026-11-10, 20 commits total,
  0 stars at P02 reading. This is the single largest adoption risk:
  the code is young and effectively single-maintainer.
- Unsafe surface: 265 lines mentioning `unsafe` across
  `quintrit-core/src` (9,738 lines total), concentrated in
  `block_scaled.rs`, `batch.rs`, `simd/avx512.rs`, `simd/neon.rs`,
  `lut.rs`. Safe entry points runtime-detect ISA features and assert
  buffer shapes; malformed shapes panic rather than returning errors.
  That is a contract difference from Computing's error-returning
  oracle and must be wrapped if adopted.

## Environment

- Host: cloud VM, AMD EPYC 9D25, 4 vCPUs visible, Linux x86_64.
  CPU flags include AVX2, AVX512F/BW/VL/DQ, AVX512VBMI, AVX512VBMI2,
  AVX512VNNI, AVX_VNNI. This host is **not** lab hardware: it has
  exactly the VBMI/VNNI extensions the lab Gold 6130 lacks, so the
  AVX-512 and batch paths exercised here cannot run there.
- Toolchain: rustc 1.100.1, cargo 1.100.1, release profile opt-level 3
  for the harness. Quintrit's own workspace release profile (fat LTO,
  panic=abort) was not used for the harness build.

## Upstream build and tests

`cargo test -p quintrit-core` at the pin: **all 43 tests pass**
(unit, api_contract, gemv, kernel, pack, quintrit_variants, doctest),
including exhaustive 243-state roundtrips and SIMD-vs-brute-force
ground-truth comparisons. Wall time about 2m09s in debug, dominated
by one AVX-512 worst-case-magnitude variant test (~82s). No build
failure from MSRV/edition on this toolchain; a toolchain older than
Rust 1.98 would refuse the crate, which is a real constraint for any
canon toolchain pin.

## Semantics established before comparison

- Encoding: velurex radix (1, 3, 9, 28, 84), five trits per byte,
  valid bytes 0..=250, sentinels 251..=255. Computing's E01 base-3
  codec uses radix (1, 3, 9, 27, 81), valid 0..=242. Over all 243
  states the two encodings produce the identical byte for only 27
  states: **the formats are not byte-compatible**, and neither is a
  drop-in for the other or for ggml TQ1_0 without transcoding.
  Planar layout also differs: Quintrit packs 160-trit blocks as five
  planes of 32; E01 packs consecutive groups of five.
- Kernel contract: raw exact integer product, no scales in the
  qualified paths (`block_scaled` exists but was not qualified).
  Output is `f32` holding the exact integer; exactness is bounded by
  `MAX_GEMV_COLS = 131072` (127 * 131072 < 2^24). Beyond that K the
  f32 result is not guaranteed exact — an explicit incompatibility
  with the i64 oracle's unbounded-K contract.
- Shape contract: rows must be a multiple of the tile height (32 for
  the AVX2 LUT path, 64 for AVX-512 and the batch path); arbitrary M
  requires padding by the caller. K is arbitrary (tails handled).
  B > 1 on x86 without AVX512VNNI means repeating the GEMV per token:
  the batched kernel's only x86 vectorized variant requires
  AVX512F+BW+VBMI+VNNI, otherwise `BatchKernel::best()` returns
  `None` and only the Portable (scalar definition) batch remains.
- The non-wide LUT path (`gemv_lut_1xn`) saturates table entries to
  i8 and is exact only for small activations. Demonstrated below;
  the wide (hi/lo split) path is the full-int8 exact path.

## Exactness vs E01 oracle

Harness: `qualification/e02-quintrit/main.rs` (standalone artifact,
not part of the library crate; depends on `computing-oracle` and the
pinned `quintrit-core` checkout by path). Same deterministic inputs
to both sides, elementwise exact comparison of Quintrit's f32 output
against the i64 oracle. Paths per case: AVX2 wide GEMV repeated per
token, AVX-512 wide GEMV repeated per token, batched AVX512VNNI,
batched Portable.

All cases passed exactly:

| Case | B | M | K | Paths |
|---|---|---|---|---|
| random, 33% zero weights | 1 | 64 | 5, 7, 33, 160, 161 | all 4 |
| random, 33% zero | 1 | 128 | 640 | all 4 |
| random, 90% zero | 1 | 64 | 3072 | all 4 |
| random, 33% zero | 4 | 64 | 640 | all 4 |
| random, 50% zero | 16 | 128 | 1024 | all 4 |
| random, 33% zero | 3 | 64 | 999 | all 4 |
| all x=-128, w=+1 | 2 | 64 | 640 | all 4 |
| all x=127, w=+1 | 2 | 64 | 640 | all 4 |
| x alternating -128/127, w alternating | 2 | 64 | 640 | all 4 |
| all zero weights / all zero activations | 2 | 64 | 640 | all 4 |
| parallel drivers, 4 threads | 1 | 256 | 640 | AVX2 wide, AVX-512 wide |
| M=32 tile shape | 1 | 32 | 333 | AVX2 wide only |

Pack/unpack planar roundtrip also verified on every random case.

Explicitly separated incompatible cases:

- Non-wide `gemv_lut_1xn` at x=127, w=+1, K=640: 64/64 outputs
  differ from oracle (want 81280, got 48768). Not a kernel bug; the
  path's exact domain excludes full-range int8. Any adoption must
  fence this API off or use the wide path unconditionally.
- M not a multiple of 32 (or 64 for AVX-512/batch): rejected by
  assertion (panic), not computed. Caller-side row padding required.
- K > 131072: f32 output not guaranteed exact; oracle remains exact.
- Pentary weights, group scales in the qualified path, sparse
  formats: not present. Pentary remains unserved, as in P02.

## ISA dispatch: here vs lab CPUs

- This VM: `avx512_supported() = true`,
  `BatchKernel::best() = Avx512Vnni`. All paths above ran their
  vectorized kernels.
- Xeon Gold 6130 (AVX512F/BW, no VBMI, no VNNI): AVX-512 LUT path
  unavailable (requires VBMI), batch vectorized path unavailable
  (requires VBMI+VNNI). What remains is the AVX2 wide GEMV repeated
  per token — exact, and qualified here, but it leaves the AVX512
  units idle and pays per-token weight re-reads at B > 1. This is
  the measured-gap candidate for build/extend work, pending lab
  measurement.
- E5-2680 v4 (AVX2): same AVX2 wide GEMV path; no batch kernel.
- Neither lab host was available for this receipt; the above is
  dispatch logic read at the pin plus flags, not lab evidence.

## Raw metrics (this VM only, single thread)

Median of 21 reps (7 for B=16), warmup excluded, LUT build included
for Quintrit GEMV paths, pack/transform excluded (load-time).
Dense-equivalent GOPS = 2*B*M*K / time, per qualification.md
definition; not hardware GOPS and not comparable to any baseline
claim. The scalar oracle column is context for the oracle's cost,
not a competitor.

| Shape | Quintrit AVX2 wide | Quintrit AVX-512 wide | Quintrit batch VNNI | E01 scalar oracle |
|---|---|---|---|---|
| B=1 M=1024 K=1024 | 0.038 ms (54.9) | 0.011 ms (195.0) | — | 4.115 ms (0.5) |
| B=1 M=4096 K=4096 | 0.600 ms (55.9) | 0.159 ms (211.2) | — | 66.366 ms (0.5) |
| B=16 M=4096 K=4096 | 9.465 ms (56.7) | 2.503 ms (214.5) | 1.563 ms (343.5) | 250.377 ms (2.1) |

Reading, narrowly: on a VBMI/VNNI host the AVX-512 path is roughly
3.8x the AVX2 path at these shapes, and the VNNI batch a further
1.6x at B=16. On the lab Gold 6130 only the AVX2 column is
reachable, which is precisely the gap P02 predicted. No conclusion
about BitNet/T-MAC/llama.cpp/oneDNN is licensed by these numbers;
that is E03 on lab hardware.

## Verdict

Quintrit **qualifies** as the adopt/extend candidate for ternary
INT8 GEMV: exact against the E01 oracle on every compatible case,
upstream tests green at the pin, permissive license, single
dependency. Adoption is not yet decided; the open risks are
project youth (20 commits, single maintainer), MSRV 1.98 / edition
2024, panic-based shape contract, f32 output with K bound, tile-row
shape constraint, NOTICE obligations, and the absence of any
vectorized batch or AVX512-without-VBMI path for the lab hosts.

Implication for adopt/extend/build: building a competing ternary
GEMV kernel is not justified by anything measured here. The
defensible build/extend surface remains the gaps: AVX512F/BW
without VBMI, batched GEMM without VNNI, adaptive sparse, pentary.
Whether those gaps are worth closing depends on lab-host numbers
(E03 baselines plus Quintrit AVX2 on Gold 6130) that do not exist
yet.

Remaining E02 scope: Candle as integration host (second candidate,
separate session). E03 remains HOLD_OWNER_GO.
