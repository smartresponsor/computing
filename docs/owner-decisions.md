# Owner decisions

Decision log for choices only the repository owner can make. Entries are
append-only; a later entry supersedes an earlier one explicitly, never by
silent edit.

## OD-2026-12-19-E01 — GO for E01 oracle harness despite implementation HOLD

- Date/time: 2026-12-19 21:40 CST (America/Chicago).
- Decision: the owner explicitly authorized starting code despite the
  planning-only implementation HOLD recorded in the planning baseline
  (master `2d579b7aead643d8ad894ba21643afce39ed05fc`): "Даю GO на код
  вопреки HOLD — зафиксируй решение" ("I give GO for code despite the
  HOLD — record the decision").
- Scope of this GO: exactly one package, E01 independent reference
  harness — validated ternary/pentary contracts, exact base-3/base-5
  codecs, and a naive scalar i64 GEMV/GEMM oracle with contract tests.
  This is the first code package; the P21 owner checkpoint and E00
  admission sequence in the roadmap is bypassed for E01 only, by owner
  decision, not by completion.
- Not authorized by this GO: SIMD/AVX kernels, benchmarks, performance
  claims, group scales or quantization implementation, sparse formats,
  dependency admission, license grant (D08 remains open), release, or
  production activation. All other E-series packages remain
  HOLD_OWNER_GO; planning packages P01–P21 remain open.
- Governance note: `smartresponsor/gating` is now public and was checked
  at HEAD `33757c64f41134917aaab95c16d6f55814004d31` on 2026-12-19. Its
  `docs/canon-rule-contract.md` states the Rust profile remains deferred;
  PAQ-12 qualification is not complete. No Rust PASS is claimed for this
  work; native checks (rustfmt, clippy, tests) are evidence, not canon
  admission.
- Evidence: `cargo test`, `cargo clippy --all-targets -- -D warnings`,
  and `cargo fmt --check` results are recorded in the E01 pull request.

## OD-2026-12-19-E02 — GO extension for E02 Quintrit qualification

- Date/time: 2026-12-19 22:23 CST (America/Chicago).
- Decision: the owner explicitly extended the GO to package E02 for
  Quintrit as the first candidate: "Расширяю GO на E02 — квалифицируй
  Quintrit" ("I extend the GO to E02 — qualify Quintrit"), following
  the P02 competitive inventory merged in PR #2.
- Scope of this GO: qualify `quintrit-core` at the P02 pin
  `7069d80c91de34178204a7baf1ee915bff62ef1c` against the E01 oracle —
  build and upstream tests, exactness on identical inputs, ISA
  dispatch capture, raw local metrics, and a receipt document
  (`docs/e02-quintrit-qualification.md`). No Quintrit code is copied
  into this repository and no dependency is admitted to the library
  crate by this decision.
- Not authorized by this GO: E03 baselines, Candle qualification
  (remaining E02 scope, separate session), kernel implementation,
  performance claims against baselines, license grant (D08 remains
  open), release, or production activation. All other E-series
  packages remain HOLD_OWNER_GO.
- Governance note: PAQ-12 qualification is not complete and no Rust
  PASS is claimed; this receipt is evidence, not canon admission.

## OD-2026-12-19-E03 — GO extension for E03 BitNet baseline

- Date/time: 2026-12-19 22:35 CST (America/Chicago).
- Decision: the owner explicitly extended the GO to package E03 for
  BitNet as the first non-Rust baseline: "Расширяю GO на E03 —
  BitNet baseline" ("I extend the GO to E03 — BitNet baseline"),
  following the E02 Quintrit qualification merged in PR #3.
- Scope of this GO: qualify `microsoft/BitNet` at the P02 pin
  `0b341e582afbf9e1011f24744b554c96a3477eb5` (ggml fork submodule
  `390c307752ab78fd8189f359d6954c9ba1be74af`) at kernel level
  against the E01 oracle — build, exactness on identical inputs,
  ISA capture, raw local metrics, and a receipt document
  (`docs/e03-bitnet-baseline.md`). No BitNet code is copied into
  this repository and no dependency is admitted to the library
  crate by this decision.
- Not authorized by this GO: T-MAC, llama.cpp, oneDNN baselines
  (remaining E03 scope), Candle qualification (remaining E02
  scope), kernel implementation, performance claims for lab
  hardware, license grant (D08 remains open), release, or
  production activation. All other E-series packages remain
  HOLD_OWNER_GO.
- Governance note: PAQ-12 qualification is not complete and no Rust
  PASS is claimed; this receipt is evidence, not canon admission.

## OD-2026-12-20-E04-PROTOTYPE — GO for bounded integration prototype

On 2026-12-20 (America/Chicago) the owner replied "Do it" to the
proposal to start the independent Computing numerical API and connect
a first existing backend now, while postponing custom optimized kernels
until measurements on the Xeon lab. This authorizes a bounded prototype
using admitted upstream code. It does not finalize E04's product decision
or authorize a production release, proprietary reuse, new SIMD kernels,
model downloads, or wider E-series execution. D08 remains open.

The first integration consumer is the research test harness; a production
consumer remains undecided. Quintrit is isolated in a standalone
`prototype/` crate with its own pinned lockfile and Rust 1.98 minimum.
This exercises P06's explicit different MSRV/unsafe-dependency revisit
trigger and leaves the independent E01 oracle dependency-free.

## OD-2026-12-20-E04-BITNET — GO for second existing backend

The owner replied "Go" to the next-step proposal after PR #16:
connect BitNet to the same numerical API so both existing backends
can be compared independently. Scope: extend the bounded integration
prototype only, with the existing E03 pin linked in an isolated native
worker, exact reference checks and explicit backend selection.
No new optimized kernels, lab performance claim, model release or
final E04 product decision. No proprietary source copied.

## OD-2026-12-20-E04-SCREEN — GO for bounded comparative screening

Following PR #19 the owner replied "Go" to the proposed comparative
benchmark of the three integrated backends. Scope is the isolated VM
screening harness, exactness and separately measured phases only.
The physical Xeon lab, P09 decision-grade qualification, new optimized
kernels, release and final E04 product decision remain unauthorized.
See `docs/e04-backend-screen.md`.

## OD-2026-12-20-E04-REUSE — GO for immutable prepared weights

After PR #20 the owner replied "Go" to the proposal to eliminate
repeated weight packing in Quintrit and BitNet. Scope: bounded
process-local prepared-weight prototypes and exploratory VM comparison.
No persistent service, custom SIMD kernels, shape-limit changes,
physical lab authorization, release or final E04 product decision.
See `docs/e04-prepared-weights.md`.

## OD-2026-12-20-E04-FINITE-SESSION — GO for bounded groups

After PR #22 the owner replied "Go" to the proposal to amortize
BitNet process startup and packed transfer over independent prepared
calls. Scope: one finite, noninteractive group, exactness qualification
and exploratory VM comparison. No background service, runtime
activation, custom kernel, physical lab authorization, limit increase,
production release or final E04 product decision.
See `docs/e04-finite-session.md`.

## OD-2026-12-20-E04-PROJECTIONS — GO for bounded realistic shapes

After PR #24 the owner replied "Go" to the proposed realistic
synthetic LLM projection qualification and comparative benchmark.
Scope: raise only the prototype logical weight cap to the bounded
18-Mi-element limit, qualify the published BitNet 2B-4T dimensions
with exact synthetic inputs and exploratory VM performance. Activation,
output, work, ISA and group bounds remain unchanged. No actual model
weights, arbitrary unbounded limits, P15 policy change, physical lab
authorization, custom kernels, production release or final E04 decision.
See `docs/e04-model-projections.md`.

## OD-2026-12-25-GPU-DIRECTION — Proposed scope reconciliation

- Owner direction: return to Computing, reconcile the CPU-only documentation and milestone with the newly available laptop GPU, and proceed; cluster is medium-term, no VM.
- This handoff records direction, not an unrestricted implementation GO. E28 is the next proposed bounded checkpoint after repository write protection is resolved and its exact harness scope is recorded. E29/E30 remain independently gated. Existing GO exceptions, PAQ-12, D08 and E04 adoption rules are unchanged.
- Evidence and limits: [M3.G local GPU qualification](gpu-qualification.md). Task RUST-24 (#539).

## OD-2026-12-26-E28 — E28 execution permission recorded

- Confirmation: on 2026-12-26 00:19 CST (America/Chicago) the owner
  confirmed in chat, in answer to whether E28 execution permission
  had been given through Vikunja or another tool: "Разрешение было,
  запишем его" ("The permission existed; record it"). Repository
  reference: Vikunja task #539 (RUST-24), as cited in draft PR #31
  and `OD-2026-12-25-GPU-DIRECTION`. The original date and exact
  wording of the permission are not present in the repository
  documents and are not reconstructed here; 2026-12-26 is the
  confirmation/recording date, not a claimed original GO date.
- Scope of this permission: the bounded E28 local GPU correctness
  and host-safety experiment on the HP Spectre x360 / GTX 1650
  Mobile, as framed by `docs/e28-gpu-correctness-scope.md`. This
  includes the historical 2026-12-25 21:30 CST unpacked/packed
  runs published in draft PR #31 and their custom PTX experimental
  path, which is an explicit E28-only departure from the scope's
  original "admitted existing interface only" wording.
- Evidence status: those historical runs matched CPU values on
  small shapes, but the P0 defect found in the historical harness
  means they are an observation, not a qualification, and host
  safety is not proven by them. The historical harness must not be
  run again; the corrected candidate in PR #31 is CPU/mock-tested
  only with live mode disabled.
- Further live runs: only inside an owner-named access route and
  time window, under the scope's confirmed limits and stop
  conditions, with no passwords, tokens, or private keys through
  chat. This record does not itself name a new live window.
- Not authorized: E29, E30, distributed/cluster execution, real
  models or model weights, a product GPU backend or production
  dispatch, speedup/readiness claims, license grant (D08 remains
  open), release, or production activation. Draft PR #31 remains
  draft until brought into the recorded scope frame.

## OD-2026-12-27-E28-STAGE1 — Stage 1 live-run permission recorded

- Confirmation: on 2026-12-27 (America/Chicago) the owner confirmed
  in chat, in answer to whether permission for the live Stage 1
  runs recorded in draft PR #33 had been given through another
  tool: "Да, разрешение было дано через другой инструмент —
  зафиксируй это" ("Yes, the permission was given through another
  tool — record it"). The original date, exact wording, and named
  time window of that permission are not present in the repository
  documents checked for this record and are not reconstructed
  here; 2026-12-27 is the confirmation/recording date, not a
  claimed original GO date.
- Scope of this permission: the bounded E28 Stage 1 live runs on
  the HP Spectre x360 / GTX 1650 Mobile recorded in draft PR #33
  (external supervisor), under the frame of
  `docs/e28-gpu-correctness-scope.md` and `OD-2026-12-26-E28`.
  This record covers those Stage 1 runs only.
- Evidence status: as claimed in draft PR #33 at recording time,
  the Stage 1 registered matrix stands at 23/23 applicable cases
  with evidence (21 guarded live GPU cases and 2 offline
  no-launch cases), peak sampled temperature 67.84 °C, with idle
  return after the runs. This is recorded at the level of that
  claim, not independently re-verified here. It is not a
  qualification of E28 as a whole: PR #33 itself records E28
  still in progress, Stage 2 at 0/122, and repeat/metamorphic
  requirements still outstanding. No speedup, readiness, or
  production claim follows from this record.
- Further live runs: Stage 2 and any further live GPU run require
  a new owner permission and owner-named access route and time
  window, under the scope's confirmed limits and stop conditions,
  with no passwords, tokens, or private keys through chat. This
  record does not itself grant that permission or name a window;
  PR #33 likewise records no further live authorization.
- Not authorized by this record: E29, E30, distributed/cluster
  execution, real models or model weights, a product GPU backend
  or production dispatch, speedup/readiness claims, license grant
  (D08 remains open), release, or production activation.
- Draft status: recording this permission does not accept or merge
  draft PR #33 (or draft PR #32); both remain draft pending a
  separate owner decision on bringing them into the recorded
  scope frame.

## Owner status note 2026-12-27 — R730 hardware checked, OS pending

- Owner report: on 2026-12-27 (America/Chicago) the owner reported
  the R730 is almost brought up, its hardware has at least been
  checked, iDRAC is disabled, and some purchases are still awaited
  before installing the operating system.
- Evidence status: this is an owner status report, not a P11 host
  report. Exact CPU, memory, storage, and instruction-flag
  configuration are not recorded here and are not inferred from
  earlier documents. Lab measurement claims for this machine
  remain blocked until the OS is installed and a host report from
  the machine itself is recorded under P11, with measurements
  under P09/P10 and separate owner permission naming the machine.

## OD-2026-12-28-E30-MODEL-FIRST — Research sequence

- Owner confirmed after E30 proceed to one real model (2026-12-27 20:03 CST), then reiterated continuation of the agreed plan; no additional synthetic campaigns merely for coverage.
- E30 decision design only: CPU-first, explicit bounded selection, no production activation. Model choice, license, actual execution and any new live scope are separately reviewed. Physical server CPU qualification can progress independently. See [E30 decision](e30-device-selection-decision.md).


## OD-2027-01-01-E22-SINGLE-STREAM - Scope clarification

- Owner clarified the original consumer hypothesis: one agent/one inference sequence on an inexpensive single-processor system, then the same research on affordable older server CPUs with increasing core allocation. Carry forward measured Gold CPU/GPU comparisons within their original operator or model evidence boundaries. Determine useful CPU scaling and when GPU investment is justified at equivalent workload/quality; saturation alone does not establish GPU crossover. Virtualization is only an optional measurement control. Do not start a new research track or discard completed evidence.
- [Prospective scope amendment](../qualification/e22-portable-benchmark/single-stream-amendment-20270101.md): documentation-only GO; separately authorize readiness, a frozen runnable matrix and timed execution. Historical multi-session proposals remain recorded but are deferred. No modification to archived results, original protocol or checksum files.
