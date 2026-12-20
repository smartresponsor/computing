# E04 integrated backend screening — 2026-12-20

**Status: exactness PASS on bounded fixtures; exploratory only.** No
P07 implementation decision, production admission, or physical lab run.
The owner authorized this isolated comparison after PR #19. The previous
raw-kernel E02/E03 numbers are not the corrected integrated API.

## Reproduction

Use the pinned dependency versions and clean source builds documented in
`prototype/bitnet/README.md`. From the repository root:

```sh
bash prototype/bitnet/native/build.sh /absolute/BitNet /absolute/new-build
cargo build --manifest-path prototype/bitnet/Cargo.toml --locked --release --example screen
python3 qualification/e04-screen/run.py \
  prototype/bitnet/target/release/examples/screen \
  /absolute/new-build/bitnet-runner /absolute/new-receipt.json
```

The driver generates one input per fixture (seed 20261220, full signed
INT8 range, unstructured ternary weights), pins one permitted logical CPU,
sets Rayon to one thread, and checks exact output before collecting
samples. Every subsequent output is compared to the i64 oracle. The
default API path is timed without instrumentation; separate calls
instrument the same Quintrit wide path and the corrected BitNet tiled
worker. The latter uses a fresh process for each profile call. Neither
phase measurement includes input validation, all allocations or process
transport; do not subtract medians to infer transport cost. The default
worker protocol remains binary-only stdout; opt-in `--profile` reports
four phase durations on stderr.

Warmup is at least five calls and 200 ms for each backend. 16 forward/
reverse blocks give 32 end-to-end samples per backend per fixture, with
16 phase samples each for the accelerated backends. S8 repeats at start,
middle and end. Raw samples, input and output hashes, source and binary
hashes, compiler, affinity and limitations are in
[attempt 1](benchmarks/e04-screen-20261220-attempt1.json) and
[attempt 2](benchmarks/e04-screen-20261220-attempt2.json). Attempt 1
overlapped a local test compilation and BitNet drift exceeded 5%; retain
it as invalid for decision use. Attempt 2 ran after tests, and all three
sentinel drifts were below 5%. This does not establish otherwise-idle
hardware or decision eligibility.

## Exploratory results

Isolated cloud VM, Intel Xeon Platinum 8573C, one logical CPU; not the
owner's R740xd/Gold 6130 or R730xd. Median milliseconds from attempt 2:

| B × M × K | Oracle API | Quintrit API | BitNet API | Quintrit pack / kernel | BitNet pack / kernel |
|---|---:|---:|---:|---:|---:|
| 1 × 1024 × 1024 (S8 start) | 2.531 | 2.287 | 7.296 | 0.201 / 0.022 | 1.408 / 0.024 |
| 4 × 1024 × 1024 | 4.224 | 2.308 | 7.927 | 0.205 / 0.087 | 1.392 / 0.051 |
| 16 × 1024 × 2048 | 20.056 | 5.257 | 16.452 | 0.399 / 0.761 | 2.815 / 0.353 |
| 64 × 1024 × 1024 | 37.034 | 4.059 | 24.164 | 0.192 / 1.504 | 1.440 / 0.784 |

All four distinct fixtures and the repeated S8 checks matched exactly.
At B=64 the measured native BitNet arithmetic phase was shorter than
the repeated Quintrit GEMV, but its current *whole API* was slower.
BitNet re-packs each tile and starts a worker for every call; these
costs matter more than raw arithmetic in this prototype. Quintrit
also repeats validation and packing. This is evidence to consider
reusable prepared inputs/weights and transport amortization before
writing custom optimized kernels, not evidence for a new ISA kernel.

S1–S7 cannot enter either prototype: M*K exceeds the current
4,194,304-element admission limit. The three proxy shapes are explicitly
exploratory substitutes, not P09 primary decision shapes. The large
shape limits, long-lived input format and memory/lifetime contract must
be qualified before raising limits. Cold-start, effective resident
memory, counters, energy, NUMA, frequency/thermal evidence, secondary
density and held-out seed measurements remain outstanding. No model
quality or Gold/E5 performance claim follows. No changes to automatic
backend selection or existing arithmetic algorithms.

Native build and tests: 12 oracle tests, 4 prototype tests (including
the new profiled-path parity and refusal checks), 3 runner tests
(including full-range/tiled cases), Clippy with warnings denied for
both prototype crates, and rustfmt. No license decision or new
dependency.
