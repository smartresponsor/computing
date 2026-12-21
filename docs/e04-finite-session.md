# E04 prototype — finite groups of independent prepared calls

Status: bounded integration GO following PR #22. This is not a
persistent service, interactive decoding session or custom numerical
kernel. All requests must be known before execution.

## Contract

`PreparedWeights::execute_many(&[ActivationBatch { activations, batch }])`
accepts 1–64 independent matrices sharing one immutable prepared weight
matrix. Each frame is validated before execution; summed batch, input,
output and multiply-add terms obey the existing single-operation
resource bounds, not 64 times those bounds. Empty batches/groups,
invalid lengths, aggregate overflow and unsupported shapes return typed
errors. Results are returned in original order only if the *whole*
group succeeds. Existing `execute`, `prepare` and Auto behavior remain.

Quintrit uses its existing in-process prepared operation once per
frame. BitNet invokes one isolated native worker with `--session-v1`,
arguments count/M/K, and stdin containing:

1. count little-endian u32 batch sizes;
2. each frame's row-major activation bytes in order;
3. one immutable prepared weight matrix (tile-ordered I2_S codes).

No weights are transmitted again inside the group. Native validates
the full stream (including no trailing data and no reserved code),
frame count, frame dimensions and aggregate bounds before any
computation. It reuses scratch sized for the maximum frame and retains
the original per-frame GEMM/GEMV selection, including the corrected
1920-column ceiling. All outputs are accumulated and checked before
writing concatenated little-endian i64 arrays. Rust checks worker
success, exact full output size and every numerical bound before
returning any result. It partitions by the validated frame dimensions.
A process failure or malformed output invalidates the entire group.
The existing 30-second worker deadline covers the whole group. The
process exits; no background daemon, persistent file/cache, or
runtime changes. A later group launches a new worker. Groups cannot
model an autoregressive sequence in which later inputs require prior
outputs, and per-frame amortized time is not individual response latency.

## Qualification

12 independent oracle, 5 prototype, and 10 runner tests passed (27
total), including mixed per-frame B, wide-tail/extreme/tiled parity
through K=16384, repeat group isolation, invalid later frame,
aggregate bound, oversize group, empty frame, truncated/trailing
protocol input, reserved codes, unknown mode, partial/failed/excess
worker output. The mock worker only accepts the group protocol and
refuses per-frame launches. Clippy warnings denied on both prototype
crates and rustfmt checks passed; existing pinned AVX2 native build
and C warnings denied. No new dependencies.

## Exploratory amortization screen

[Full samples and provenance](benchmarks/e04-session-20261220.json).
One pinned logical CPU on an isolated Xeon Platinum 8573C VM.
All prepared weights were outside the timing interval; identical
seeded independent frames compared against the i64 oracle on every
call. Each mode warmed at least five group calls and 200 ms;
eight forward/reverse ABC/CBA blocks yielded 16 samples per mode.
Numbers are median **whole group wall-time divided by number of
frames**, not interactive single-request latency.

| B × M × K per frame | Frames | BitNet separate ms/frame | BitNet session ms/frame | Quintrit group ms/frame |
|---|---:|---:|---:|---:|
| 1 × 1024 × 1024 | 16 | 3.311 | 0.274 | 0.030 |
| 4 × 1024 × 1024 | 16 | 4.129 | 0.414 | 0.124 |
| 16 × 1024 × 2048 | 4 | 4.440 | 1.688 | 0.895 |
| 64 × 1024 × 1024 | 2 | 6.572 | 4.427 | 1.946 |

The finite group lowers BitNet overhead markedly, about 12.1x at B=1
and 16 independent requests, but Quintrit remains faster on these
bounded proxy workloads. That is not a lab or algorithmic superiority
claim; the native kernels were not changed. Full-size P09 shapes,
physical Gold/E5 hosts, held-out seeds, drift, memory/energy and model
quality remain outstanding. Do not select a production backend or
build a new SIMD kernel based on these numbers.

Reproduce after native/build.sh with the pinned source:

```sh
cargo build --manifest-path prototype/bitnet/Cargo.toml --locked --release --example session
python3 qualification/e04-screen/session.py \
  prototype/bitnet/target/release/examples/session \
  /absolute/new-build/bitnet-runner /absolute/new-receipt.json
```
