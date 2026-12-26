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
- 2026-12-25, Vikunja #539 comment #2675: experimental E28 artifacts are published at qualification/e28-experimental on baseline cdd7fb5a8223c2ede949ac7325eb6554998e8b5d. Authorization remains HOLD_OWNER_GO. The packed backend is not production-ready. E29 and E30 stay independently gated.

- Vikunja #539 comment #2690 independent review: retain the historical E28 bytes as inert evidence, do not run the old Python harnesses (P0 CUDA JIT size ABI defect). A separate corrected Python candidate is offline review only. E28 remains HOLD_OWNER_GO; E29/E30 remain separately gated. No runtime or production approval.
