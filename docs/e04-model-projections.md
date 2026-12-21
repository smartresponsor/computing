# E04 prototype — qualification of model-shaped projections

Status: bounded prototype GO following PR #24. No model weights,
inference, model quality, physical lab, production admission or custom
kernel. The previous 4,194,304 logical weight element limit prevented
even synthetic projections of a real low-bit model.

## Scope and resource admission

The pinned [Microsoft BitNet b1.58 2B-4T configuration](https://huggingface.co/microsoft/bitnet-b1.58-2B-4T/blob/480c6f0141c56fc5a1634662b7e92ec2eed3f3ad/config.json)
specifies hidden width 2560 and intermediate width 6912. This gives
the synthetic output×input shape pair 6912×2560 and 2560×6912, each
17,694,720 ternary values, plus a 2560×2560 projection. A 1024×1024
control preserves continuity with previous screens. We use only
the dimensions; inputs are generated, not model tensors.

Raise **only** the logical weight cap to 18,874,368 (18 Mi elements),
sufficient for these shapes and 4096×4096. The activation and output
matrix limits stay at 4,194,304 elements, maximum dimension at 131,072,
and aggregate work at 134,217,728 products. Rust shared admission and
the native bridge enforce the same weight limit before use. The existing
BitNet 65,536 inner-dimension bound, 128-element alignment, corrected
1920-wide tiles, exact f32 transport checks, worker deadline and
group aggregate limits are unchanged. In particular, B=8 at either
17.7M projection remains rejected by the work bound. No shape-specific
exception or caller-controlled relaxation. The independent oracle has
no new dependency and the prepared weight representation is unchanged.

Logical weight count is not total process memory: for the largest
admitted logical matrix, dense i8 inputs require 18 MiB, BitNet
retained packed bytes 4.5 MiB, plus native tile/scratch, validation,
transport and output allocations. Quintrit retains its own transformed
format. Full consumer-declared peak memory and concurrency accounting
remain P15 planning/qualification work; this slice changes a bounded
prototype limit, not the P15 design or policy. P09's large rectangular
11008×4096 pair still exceeds the new weight cap; larger B cases also
remain blocked by aggregate work.

## Verification

12 oracle, 6 prototype, 12 runner tests passed (30 total). Both
large rectangular shapes and the square projection are checked through
raw, prepared and finite-group backends against the exact i64 oracle
using extreme signed activations and positive weights. The comparison
harness checks unstructured ternary/INT8 data and every timed output.
Boundary checks cover the exact 18-Mi-element logical cap, above-cap
refusal, unchanged activation/output/work bounds, and native rejection
of aggregate or weight overflow before reading matrix data. Native
AVX2 build, C warnings denied, Clippy warnings denied, and formatting
checks. No new dependency.

## Exploratory performance screen

[Raw receipt](benchmarks/e04-projections-20261220.json) includes the
input/output SHA-256 hashes, seeded input generation, all samples,
preparation timings, pinned CPU, compiler and binary/source hashes.
One pinned logical CPU on the cloud Xeon Platinum 8573C VM, not
Gold 6130 or E5-2680 v4. Five preparations per backend including
the first call; subsequent median excludes the first. Each timed
scenario warms at least five calls and 200 ms, then collects 16
samples per backend in ABBA order. No held-out seed or drift sentinel:
screening only. All results are exact versus the independent oracle.

| M × K | Quintrit B1 ms | BitNet B1 ms | Quintrit B4 ms | BitNet B4 ms | Quintrit group4 ms | BitNet group4 ms |
|---|---:|---:|---:|---:|---:|---:|
| 1024×1024 | 0.031 | 4.335 | 0.113 | 4.355 | 0.135 | 4.371 |
| 6912×2560 | 0.473 | 11.528 | 1.745 | 11.570 | 1.875 | 13.721 |
| 2560×6912 | 0.478 | 9.440 | 1.902 | 11.406 | 1.877 | 11.487 |
| 2560×2560 | 0.158 | 6.771 | 0.710 | 6.768 | 0.723 | 6.765 |

Median wall time in milliseconds, prepared weights retained between
calls. B1 includes the BitNet worker startup and prepared transfer;
it is not isolated arithmetic latency. B4 is a single matrix request
with four rows, while group4 is four independent B1 frames, delivered
as one finite group. The B4 and group4 rows are whole-request/group
times, not times per token. Preparation is reported separately below.

| M × K | Quintrit prep ms (later median) | BitNet prep ms (later median) | Quintrit retained bytes | BitNet retained bytes |
|---|---:|---:|---:|---:|
| 1024×1024 | 2.328 | 7.295 | 210944 | 262144 |
| 6912×2560 | 37.641 | 86.796 | 3538944 | 4423680 |
| 2560×6912 | 36.587 | 87.329 | 3543040 | 4423680 |
| 2560×2560 | 14.049 | 34.828 | 1310720 | 1638400 |

Retained byte counts exclude scratch, allocators and transport.
The first preparation and all later samples are in the JSON; they
are not fresh-process cold-start qualification. On these bounded
model-shaped workloads Quintrit remains the faster *integrated* API;
that does not establish a faster native arithmetic kernel or a
physical-lab result. The gap motivates an explicit isolated transport
experiment only if needed, or proceeding to host inventory and the
P09 lab comparison. Neither custom kernels nor final E04 adoption
can be inferred. The larger P09 shapes, held-out seeds, thermals,
frequency, memory/energy evidence, full model quality, and host
qualification are still open.

Reproduce after native/build.sh with the admitted pinned source:

```sh
cargo build --manifest-path prototype/bitnet/Cargo.toml --locked --release --example projections
python3 qualification/e04-screen/projections.py \
  prototype/bitnet/target/release/examples/projections \
  /absolute/new-build/bitnet-runner /absolute/new-receipt.json
```
