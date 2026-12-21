# BitNet isolated integration

This is the second existing backend for the bounded Computing prototype.
The outer `Executor::execute(Backend, Request)` consumes the same
request/result/error types as the in-process prototype. It can explicitly
select Oracle, Quintrit or BitNet. Auto retains the previous selection
policy until P09-comparable lab evidence justifies changing it.

The locally compiled C worker links the same pinned BitNet/ggml CPU
library qualified in E03. The Rust core remains free of foreign unsafe
calls and process I/O. Worker execution is bounded by a 30-second
deadline, uses private per-invocation files, receives only validated
tensor bytes and dimensions, and rejects nonzero exit, incomplete or
out-of-range output. The worker must be built and trusted by the caller;
this is not an untrusted executable sandbox. No binary is distributed.

The library build uses AVX2, FMA, F16C, BMI2 and SSE4.2, all guarded by
runtime checks. BitNet requires positive dimensions and K divisible by
128, K <= 65536 to guarantee exact f32 transport even before activation
sum subtraction. Unsupported requests return typed errors: no fallback
for explicitly requested BitNet. The C bridge repeats shape, resource,
weight and output checks independently.

## Reproduce on Linux x86-64

Use Git, CMake, GCC and Rust >=1.98. Obtain the pinned checkout according
to [E03](../../qualification/e03-bitnet/README.md). Build in a new
directory (the script checks both pins and clean source trees):

```sh
bash native/build.sh /absolute/BitNet /absolute/empty-build
export COMPUTING_BITNET_WORKER=/absolute/empty-build/bitnet-runner
cargo test --locked
cargo test --release --locked
cargo fmt --check
cargo clippy --all-targets --locked -- -D warnings
```

No new SIMD implementation, application runtime or model weights.
The initial integration qualification below predates subsequent
exploratory VM benchmarks; see [current status](../../docs/implementation-status.md). See the IP register for MIT obligations and
remaining fork review before source reuse or redistribution.

## Exactness correction discovered during integration

The untiled upstream AVX2 GEMV at the E03 pin returned +2,097,152
for K=16,384, all x=-128 and w=+1; the oracle returned -2,097,152.
The previous E03 large-K random case did not cover this extreme.
Inspection of upstream `ggml_vec_dot_i2_i8_s_1x1` confirms 16-bit
accumulation across 32 blocks before widening. A lane can receive eight
code*activation terms per block (each magnitude <=256). The worker
therefore limits each call to at most 15 blocks (K-tile 1920):
15*8*256=30720, inside signed 16-bit range. It corrects each raw partial
sum and accumulates it in i64. No upstream source or SIMD kernel is
modified. This conservative shared tiling also protects GEMM tail paths.
The original E03 timing measurements do not describe the corrected
wrapper; future measurements must account for this tiling and transport.

## Validation receipt (2026-12-20)

Isolated Linux x86-64 CPU with required ISA, Rust 1.100.1, GCC 14.2 and
CMake 3.28.3. Built exact E03 pins, AVX2-only flags. Upstream compilation
emitted existing C/C++ warnings; the local C worker built with
`-Wall -Wextra -Werror`. The original 12 oracle tests and 4 Quintrit
prototype tests passed. The 3 outer runner tests passed in debug and
release: 36 exact BitNet comparisons across shape/density/extreme cases,
including GEMM tails, 1920/2048/4096 and 16384, cross-backend parity,
unsupported inputs, and failed/empty worker output. Rustfmt and Clippy
with warnings as errors passed. The runner's lockfile has precisely the
same external source pins/checksums as the prototype lockfile.
No timing or lab claim is made.

A second clean build via `native/build.sh` succeeded; release tests
passed against that bridge as well. Direct malformed protocol fixtures
(K=127, short input, invalid weight, extra input) returned nonzero with
no output; valid -128 x +1 at K=128 returned -16384.

### Explicit prepared-weight prototype

Use `Executor::prepare(Backend::Quintrit | Backend::BitNet, weights, rows, cols)`
followed by `PreparedWeights::execute(activations, batch)` for repeated
independent requests. Preparation is immutable and executor scoped;
packed bytes cannot be imported or exported. BitNet still launches a
bounded worker per call. Existing one-shot and Auto behavior is unchanged.
See [contract and exploratory evidence](../../docs/e04-prepared-weights.md).

### Bounded groups

`PreparedWeights::execute_many(&[ActivationBatch { activations, batch }])`
uses one BitNet process for up to 64 known independent frames, subject
to the existing resource bounds applied to the aggregate. Quintrit
keeps its in-process prepared path. Any failure invalidates the whole
group. See [finite group contract and measurements](../../docs/e04-finite-session.md).
