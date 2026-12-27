# Computing — implementation status and specification crosswalk


The optional packed SM75 Rust CUDA loader at `optional/computing-ptx-sm75` is offline-qualified and held by default (`LIVE_QUALIFICATION_ENABLED=false`, `PRODUCTION_READY=false`). The exact separately built owner Stage 1 worker from signed commit `e4a396612a735787d2c145458c9e56334c998fc3` passed two actual supervised GEMV cases, ternary [157,40] and pentary [506], with exact oracle and cleanup verification; see [PR #33 evidence](https://github.com/smartresponsor/computing/pull/33). This is not full E28 qualification and does not requalify the historical Python archive. E29/E30 remain HOLD; no production or performance claim.

GPU scope reconciliation (2026-12-25). Historical artifacts were published against cdd7fb5a8223c2ede949ac7325eb6554998e8b5d and rebased onto the E28 scope frame in master. [M3.G local GPU qualification](gpu-qualification.md) keeps the owner-reported device smoke tests as host evidence only; those smoke numbers are not a Computing correctness or performance result. E28 historical experimental artifacts (DO NOT RUN) are archived at [qualification/e28-experimental](../qualification/e28-experimental/RECEIPT.md) and the backlog status is in_progress under OD-2026-12-26-E28 (bounded experiment only; historical runs are observation, not qualification). CPU oracle sources match 28b1fd9e7b74579038af2fa2d5025217b63feaae. E29 and E30 remain not started, and E04 final adoption remains undecided. The packed backend is not production-ready; the historical JIT size ABI defect requires separate host-safety requalification. Python candidate review is offline-only.

Reconciled 2026-12-20 (America/Chicago), against master
`e76310184d1292d548403c6621fc62ce99389240` (P16 merged in PR #26).
This is a status index, not a new normative architecture, license,
production release, or authorization. Target specifications P04–P16
remain planning drafts. Recorded exceptions in [owner decisions](owner-decisions.md)
authorize only bounded prototypes. The top-level backlog HOLD token
is a conservative default; a package's explicit owner GO and exact
scope are the exceptions. Neither a drafted P-package nor an
integrated prototype constitutes PAQ-12/canon approval or final E04.

## What is actually implemented

| Evidence | Current capability | Boundary |
|---|---|---|
| E01 independent oracle, `src/` | Exact i64 ternary/pentary GEMV/GEMM; base-3/base-5 digit groups, checked shape and code errors | No complete P13 versioned row-wise tensor format, scales or model quantizer; P10 Python/NumPy independent reference still planned |
| [E02](e02-quintrit-qualification.md), PR #16 | Quintrit full-range wide AVX2; explicit selector, repeat GEMV for batch rows | Non-wide LUT excluded: demonstrated silent saturation |
| [E03](e03-bitnet-baseline.md), PR #19 | BitNet pinned AVX2 bridge, true batched path and tails, exact tiled correction | Unfenced upstream GEMV fails at extreme K; 1920-element tiles, raw-partial correction and i64 accumulation are mandatory; initial E03 timings not corrected-wrapper timings |
| [PR #20](e04-backend-screen.md) | Paired exploratory CPU VM comparison with phase and exactness evidence | No owner lab or full P09 decision result |
| [PR #22](e04-prepared-weights.md) | Immutable executor-scoped prepared weights, both candidates | Opaque upstream formats; no import/export, serialization or P13 metadata contract |
| [PR #24](e04-finite-session.md) | Finite group of at most 64 already-known requests, one BitNet worker and weight transfer per group | No interactive or autoregressive session, no persistent or background worker, no latency claim from amortized throughput |
| [PR #25](e04-model-projections.md) | Realistic synthetic 6912×2560, 2560×6912, 2560×2560 projection shapes; 30 tests passed | Weight cap raised only to 18,874,368 (18 Mi elements); 4,194,304 activation/output elements, 134,217,728 multiply-add terms and ISA bounds unchanged |

The outer Rust runner is experimental and uses the pinned, locally
built native executable. It performs file-backed input/output and a
30-second child wait deadline, reaps timed-out children, validates
output size and integer bounds. No credentials, model data, system
services or production runtime are involved.

## Target-versus-implementation reconciliation

| Specification | Observed prototype | Outstanding admission or work |
|---|---|---|
| P08 numeric contract | Dense row-major, unit-scale ternary in accelerated prototype; both alphabets in E01. Scalar empty-shape semantics; explicit accelerated paths refuse unsupported zero/tile shapes. | General empty/remainder behavior, canonical padding and scale metadata where applicable. No claim of complete P08 API. |
| P12 quantization | Discrete synthetic operands, no quantization of a real model. | Quantization/calibration and model/metric approval; integer parity is not model quality. |
| P13 representation | E01 digit codecs and two opaque prepared formats; BitNet retained payload is 2 bits/weight. | Versioned canonical row-wise format descriptors, canonical tails, scale sections, full byte accounting; no disk format or format equivalence claim. |
| P14 kernels | Only existing upstream arithmetic admitted through wrappers. Exact bounds and selected paths qualified on VM; no custom SIMD. | Physical host ISA confirmation, lab proof of a measured gap; do not infer AVX512/VNNI support from claimed host names. |
| P15 executor | Validate/prepare/execute; immutable plan-like prepared value; no separate plan or caller workspace. Finite process group is atomic. | Distinct planner/plan, caller budget, resource and concurrency receipts, deterministic thread policy, cancellation handle/safe points and typed error mapping. Current catch_unwind is containment, not proof that upstream cannot panic. |
| P16 adaptive planner | Current experimental Auto uses eligible Quintrit else Oracle. BitNet explicit only; no cost-record policy, plan cache or tuning. | Future conservative Auto defaults to Oracle absent matching lab evidence; separate owner-approved implementation needed. Do not use VM timings for host-specific automatic choice. |

The target specifications are not to be retroactively weakened to
match the prototype. A prototype restriction is not an approved
contract change. P14's 1920 tile exists for exactness, not cancellation.
The current experiments explicitly pin one logical CPU and set the
Rayon limit; that is a harness configuration, not an enforced
consumer-wide thread/process budget. Prepared-byte figures exclude
allocation overhead, workspace and transport, so they are not P15
peak-memory or model memory claims.

## What the registered benchmark can currently execute

P09's original primary shapes are unchanged. Per its table:

- S1 (B1, 4096²), S2 (B4, 4096²), S8 (B1, 1024²): fit current
  prototype shape/weight/work limits; exactness, ISA and lab checks
  still required.
- S3/S4 (B16/B64, 4096²): exceed the 134,217,728 term limit.
- S5/S6 (11008×4096 / 4096×11008): exceed the logical weight limit.
- S7 (B16, 11008×4096): exceeds both.

The model-shaped projection screen is additional exploratory
evidence, not a substitution for registered shapes. P09 also
distinguishes full-range uniform INT8 (naturally includes zero)
from intentional activation sparsity; settle the conflicting old 0%
wording prospectively before decision timing. No prior decision-grade
results are reclassified. Measured full consumer wall time must
include process start/transport/teardown where used; phase medians
cannot be subtracted or summed as if jointly measured. A finite
group's per-frame throughput is not single-frame latency.

## Next development checkpoint

1. **P11 read-only inventory and scope** for one physical host first
   (prefer the R740xd/Gold 6130 if available; the R730xd/E5-2680 v4 is
   a separate host). Obtain named machine access/owner GO and verify
   ISA, topology, memory channels, frequency/thermals and idle window.
   No system configuration change required for inventory.
2. On that host, reproduce the *existing* projection screen as an
   exploratory qualification before implementing a new kernel.
   The following are reproducible build/run instructions for a
   dedicated scratch checkout **after host approval**, not a machine
   installation command. Use an approved pinned Rust toolchain and
   CMake/GCC, record versions and binary hashes, and use the signed
   canonical source corresponding to the run. No model download.

   ```sh
   git clone https://github.com/smartresponsor/computing.git computing-research
   cd computing-research
   git checkout --detach 228dacb32da74c3537522b4bbf4fa38818a32689
   git clone --no-checkout https://github.com/microsoft/BitNet.git ../BitNet-research
   git -C ../BitNet-research checkout --detach 0b341e582afbf9e1011f24744b554c96a3477eb5
   git -C ../BitNet-research submodule update --init 3rdparty/llama.cpp
   bash prototype/bitnet/native/build.sh "$PWD/../BitNet-research" "$PWD/../bitnet-build-research"
   export COMPUTING_BITNET_WORKER="$PWD/../bitnet-build-research/bitnet-runner"
   cargo test --locked --release --manifest-path prototype/bitnet/Cargo.toml
   cargo build --locked --release --manifest-path prototype/bitnet/Cargo.toml --example projections
   python3 qualification/e04-screen/projections.py \
     prototype/bitnet/target/release/examples/projections \
     "$COMPUTING_BITNET_WORKER" "$PWD/../projection-receipt.json"
   ```

   The pinned revision is the verified code merge of PR #25,
   not the docs-only parent of this reconciliation. Use unique scratch
   paths and the P11 intake checklist. The existing runner records
   observable CPU and source/binary/input/output hashes; it does not
   implement all P09 measurement requirements.
3. Make P09 decision coverage real: prospectively settle density,
   held-out seed, source/pin/affinity and cost/latency definitions;
   separately qualify additional logical weight and work limits or
   formally revise the primary matrix before measuring. Implement
   full P09 phase/counter/drift/dispersion recording and independent
   cross-reference as needed. No automatic planner selection from a
   proxy screen.
4. P17 integration boundary design and P18 quality protocol are
   merged (PR #28 and PR #29). Keep framework,
   checkpoint and model terms separate. Do not authorize a custom
   kernel or final E04 selection until lab evidence and owner decision.

Outstanding: the physical host(s) and access route, a decision-grade
benchmark plan with qualified denominators, named first consumer
beyond the research harness, model and quality metric, license
choice, PAQ-12 qualification and final adopt/extend/build/stop
decision. E02/E03 remain partial candidate qualifications, not the
complete upstream inventory. No new issue or status closure is
required merely to reconcile this documentation.
