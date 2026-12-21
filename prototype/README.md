# Computing integration prototype

The owner authorized this bounded existing-backend research prototype on
2026-12-20. It exposes one consumer entry point, `execute`, for dense
unit-scale ternary matrix products.

- Independent `computing-oracle` remains dependency-free.
- `Auto` selects Quintrit wide AVX2 for its supported tile and exact
  integer transport domain; other valid shapes use the oracle.
- `Quintrit` explicitly refuses an unsupported CPU or shape; backend
  failures are errors, never an invisible fallback.
- We validate all weight values, shapes, extent products and prototype
  resource limits (131072 per dimension, 18874368 elements per weight
  matrix, 4194304 per activation/output matrix,
  134217728 multiply-add terms). Quintrit's output transport must be
  finite, integral and within the declared integer bound.
- Quintrit code is pinned, not copied; the standalone crate quarantines
  its toolchain requirement and native code from the oracle. Retain its
  Apache-2.0 LICENSE and NOTICE and the locked registry dependencies'
  notices if distributing binaries or source. No model weights admitted.

Test from this directory with Rust >=1.98:

```sh
cargo test --locked
cargo fmt --check
cargo clippy --all-targets --locked -- -D warnings
cargo test --release --locked
```

No production consumer, scaled or pentary optimized backend, prepared
weight cache, performance claim, lab qualification or release is included.
Proof of exactness is restricted to the tested cases and qualified upstream
domain. D08 remains open. The second backend is documented in [BitNet isolated integration](bitnet/README.md).
P09-matched lab comparison remains a separate scope.

## First validation receipt (2026-12-20)

Isolated Linux x86-64 environment with runtime AVX2 available; Rust
1.100.1. Original oracle: 12 tests passed. Prototype: 4 tests passed in
debug and release, including explicit AVX2 selection and reference
comparison, full-range extrema, odd K, batch tails, fallback/required
backend denial, invalid inputs and empty shapes. Clippy with warnings
as errors and rustfmt check passed. No timing or lab-hardware claims.

The pinned RustSec advisory database snapshot
`c5d0516f42507460e57f18636b3dccc07e4344cb` was checked for each locked
registry crate: crossbeam-deque 0.8.8, crossbeam-epoch 0.9.21 and
crossbeam-utils 0.8.23 are above the patched thresholds in the three
listed advisories; no entries were found for either, rayon or rayon-core.
This manual snapshot check is not a complete source-security audit or a
release approval.
