# E04 prototype — immutable prepared weights

Status: bounded integration GO, not a new kernel or a final product
decision. The owner approved this slice after PR #20 established that
packing and process overhead dominated the integrated timings.

## Contract and implementation

`Executor::prepare(Backend::Quintrit | Backend::BitNet, weights, M, K)`
returns an immutable, executor-scoped plan. Each
`plan.execute(activations, B)` validates its own B/K and output extents
and returns the existing ResultMatrix and explicit executed backend.
The input weights are validated before preparation; later changes to
the caller's original logical weights cannot affect the plan. There
is no global cache, serialization or caller-supplied prepared bytes,
no automatic backend selection change, and no silent fallback. Explicit
accelerated requests still have the existing nonzero shape/ISA/bounds
constraints; a zero batch is refused as before. All per-request resource
limits remain unchanged.

- Quintrit: the same upstream pack and wide transform, kept as an
  immutable byte vector; only activation LUT and checked GEMV output
  conversion repeat. The one-shot path shares the same implementation.
- BitNet: the same native tile packer is called once in versioned
  `--pack-v1` mode (B=1, stdin logical weights, stdout packed tiles
  in order, no inter-tile padding). Stored bytes are exactly M*K/4,
  with reserved 2-bit code 3 rejected. `--prepared-v1` consumes
  activations followed by the prepared bytes, rejects short/trailing
  or malformed bytes, recreates the existing scratch guard padding,
  and calls the same corrected 1920-wide maximum tile GEMM/GEMV.
  All partial outputs are still checked and accumulated in i64.
  The worker is the existing trusted local executable; no arbitrary
  file import, service, long-lived process or new numerical kernel.
  Each prepared call still starts one isolated process and transfers
  the packed bytes. The existing 30-second worker deadline and
  output-length/bounds checks remain.

The prepared byte count reports retained vector bytes, not allocation
overhead, peak resident memory or actual memory bandwidth.

## Qualification

Native AVX2 build using the existing pinned upstream source. 12 oracle,
5 Quintrit/prototype, and 6 runner tests passed; Clippy warnings denied
for both prototype crates; formatting checked. Tests include independent
requests with B=1/3/4/5/16, ternary patterns, full-range/extreme inputs,
K=16384 regression for the old BitNet i16 overflow, tiled and remainder
shapes, originally supplied weights modified after preparation, invalid
weights, shape/resource checks, reserved codes, short/trailing bytes,
unknown format mode and worker failure. No new dependencies.

## Exploratory reuse screen

[Raw evidence](benchmarks/e04-reuse-20261220.json) retains each timing,
environment, source/binary hashes and deterministic seed. One permitted
logical CPU on an isolated Xeon Platinum 8573C VM, not Gold 6130 or
E5-2680 v4. Four preparation blocks per backend and shape; each has 16
raw and 16 reused calls alternating ABBA, cycling four activation inputs.
Every result was compared with the independent i64 oracle. No decision
claim, no P09 held-out seed or drift sentinel.

| Shape B × M × K | Backend | Prepare ms | One-shot ms | Reuse ms | Reuse + prepare/16 ms | Retained bytes |
|---|---|---:|---:|---:|---:|---:|
| 1 × 1024 × 1024 | Quintrit | 2.107 | 2.212 | 0.028 | 0.160 | 210944 |
| 1 × 1024 × 1024 | BitNet | 8.708 | 8.588 | 3.324 | 3.868 | 262144 |
| 16 × 1024 × 2048 | Quintrit | 4.184 | 5.244 | 0.879 | 1.140 | 419840 |
| 16 × 1024 × 2048 | BitNet | 13.196 | 13.116 | 4.435 | 5.260 | 524288 |
| 64 × 1024 × 1024 | Quintrit | 2.107 | 4.062 | 1.885 | 2.017 | 210944 |
| 64 × 1024 × 1024 | BitNet | 8.889 | 10.850 | 6.578 | 7.134 | 262144 |

Median screening numbers. The amortized column is a descriptive sum
of medians, not a measured paired 16-call total. BitNet's one-shot
time here is remeasured on the same candidate and is not equated with
PR #20's timings. Reuse improves both paths; the remaining per-call
BitNet transport/process costs motivate a separately bounded session
experiment before considering custom kernels. Quintrit remains the
faster API for these fixtures; no service/product selection follows.
Full P09 shapes, memory/energy, model quality and lab qualification
remain outstanding.

Reproduce after building the pinned worker with native/build.sh:

```sh
cargo build --manifest-path prototype/bitnet/Cargo.toml --locked --release --example reuse
python3 qualification/e04-screen/reuse.py \
  prototype/bitnet/target/release/examples/reuse \
  /absolute/new-build/bitnet-runner /absolute/new-receipt.json
```
