# P04 — Product boundary specification

Status: drafted 2026-12-19 (America/Chicago). Package P04, milestone M0,
task RUST-12, authorization `planning_only`, depends P00. Deliverable:
PRD + system context + boundary matrix. Acceptance per backlog: every
component has responsibility, contract and forbidden dependencies.

This document draws the fence: what a future Computing product would own,
what stays outside it, and how the two sides talk. It does **not** decide
whether that product should exist. Adopt, contribute, extend, build or
stop is E04, after the remaining E02/E03 qualification and an explicit
owner decision. It also does not extend any owner GO: E01, E02 (Quintrit
only) and E03 (BitNet only) were authorized separately; all other
execution remains `HOLD_OWNER_GO`. The boundary below is written so that
it holds under every E04 outcome — if the answer is "adopt Quintrit" or
"extend BitNet", the same fence describes what we would take from upstream
and what we would still own around it.

## PRD — who it is for and what pain it removes

### Problem

Low-bit inference on commodity and older server CPUs is served today by
full runtimes (llama.cpp, BitNet, mistral.rs) or by young kernel
libraries (Quintrit). A consumer who already has a model pipeline, a
loader and an orchestrator, and who only lacks the inner numerical
operation — exact `Y[B,M] = X[B,K] · W[M,K]^T` with INT8 activations and
ternary `{-1,0,1}` or pentary `{-2,-1,0,1,2}` weights — must either adopt
a whole runtime or hand-roll kernels with no exactness contract. E02/E03
showed the measured gaps on the lab class of hardware (Gold 6130,
E5-2680 v4; no VNNI, no VBMI): Quintrit falls back to AVX2 GEMV repeated
per token, BitNet covers batched AVX2 but leaves AVX512 units idle and
packs 2 bits per weight, and nobody documents pentary at all
(P01 claim C05, P02, E02, E03 receipts).

### Consumer

The consumer is a program, not a person: a CLI, an external framework, a
model loader or a benchmark harness that owns files, models, tokenizer,
orchestration, networking and business logic, and calls the library for
the numerical operation only. The first concrete consumer is **not yet
named by the owner** (open question Q1 below); until it is, the contract
is written against the generic consumer in `docs/architecture.md`, and no
consumer-specific convenience API is admitted.

### What the product does

- Validates typed numerical inputs (shapes, layouts, limits, codes) and
  rejects malformed input with typed errors, never panics.
- Prepares immutable, shareable packed weights from discrete weights
  (lossless codec) and, optionally and separately, quantizes float
  weights to discrete levels (lossy, explicit accuracy gate).
- Plans execution once per shape/format/ISA: chooses a supported kernel
  variant, tiles and scratch size, with a deterministic portable
  fallback. No unsupported instruction is ever selected.
- Executes the operation exactly: integer accumulation checked against
  the i64 oracle semantics of E01; scaling, if any, is an explicit
  separate phase with its own contract.
- Reports measured facts (chosen variant, fallback reason, timing where
  measured) without inventing metrics: unknown is not zero.

### What the product does not do (non-goals)

- No graph runtime, tokenizer, model server, HTTP daemon or network
  transport.
- No proprietary disk format; existing formats (GGUF and peers) are read
  by the consumer's loader, not by the core.
- No GPU, AMX or ARM in the original CPU implementation scope; x86-64 AVX2 first,
  AVX512F/BW second, portable scalar always.
- No cloning or translating ZVD Technology_constructor (proprietary,
  evaluation only; P01 C02, P03 excluded).
- No replacement of the LLM stack, no new model architecture, no
  training framework.
- No cluster scheduling, fleet control plane or UI; a possible future
  Symfony/PHP control plane and Python experiments live outside the core
  and never get imported by it.
- No model weights are bundled, downloaded or vouched for; all weights
  are `unverified-excluded` until P03 admission (P03 register).

### Success criteria (inherited, not re-decided here)

Exact integer correctness is nonnegotiable. Value must be demonstrated
against the best admitted baseline on verified lab hardware at
equivalent quality — proposal ≥1.5x or a measured memory/energy
advantage, ≤1% quality degradation on an owner-approved metric
(P01 C11, `docs/qualification.md`). Lab hosts are still unverified, so
lab claims remain BLOCKED (P01 C06). This document freezes none of
these numbers; it only states where they will be judged.

## System context

```text
  outside (consumer owns)                inside (library owns)
 ┌───────────────────────────┐          ┌────────────────────────────┐
 │ files, model weights,     │  typed   │ validate → prepare →       │
 │ tokenizer, orchestration, │ ───────► │ plan → execute             │
 │ networking, HTTP, graph   │  values  │                            │
 │ runtime, business logic,  │ ◄─────── │ contract · tensor ·        │
 │ calibration, benchmarks   │  result  │ quantizer · codec ·        │
 └───────────────────────────┘  +error  │ kernel · planner ·         │
        ▲                               │ executor · diagnostic      │
        │ measured facts only           └────────────────────────────┘
 ┌──────┴────────────────────┐
 │ diagnostic consumer:      │   upstream code (Quintrit, BitNet/ggml)
 │ reports, receipts, gates  │   enters only through P03 admission,
 └───────────────────────────┘   at a pin, behind the same contracts
```

Rules of the fence:

- Only typed values cross inward; only results, typed errors and
  measured facts cross outward. No file paths, sockets, environment or
  global state cross in either direction.
- The core never imports the shell: no CLI, framework, benchmark,
  filesystem or network dependency inside the library. Dependencies
  point toward the mathematical contracts.
- Upstream implementations admitted in P03 (Quintrit core, BitNet/ggml,
  both admitted-with-obligations at pins) sit **behind** the kernel
  contract, never beside it: a consumer cannot tell, and must not need
  to tell, whether a kernel is ours or upstream. Excluded material
  (ZVD, BitNet-rs, all model weights) does not cross the fence at all.
- Offline calibration and benchmarks are outside the hot path and
  outside the library; they consume the public contract like any other
  consumer.

## Boundary matrix

One Rust library initially, role-first modules per `docs/architecture.md`.
"Owner" is the role accountable for the contract; today that is the
repository owner for every row, and no row is delegated to upstream —
upstream code may implement a row, the contract stays ours.

| Component | Responsibility | Contract (in → out) | Forbidden dependencies | Owner |
|---|---|---|---|---|
| contract | Typed shapes, layouts, limits, error vocabulary | Raw dimensions/limits → validated values or typed error | IO, allocation policy, every other component | Owner |
| tensor | Validated views over activations and weights | Borrowed slices + shape/layout → checked view | IO, codec internals, kernel internals | Owner |
| quantizer | Optional lossy float → discrete conversion | Floats + scales → discrete weights + metadata + error report | Inference, codec format decisions, calibration data ownership | Owner |
| codec | Lossless pack/unpack of discrete weights | Discrete weights + format version → immutable prepared weights; rejects invalid codes/lengths | Lossy decisions, IO, kernel selection | Owner |
| kernel | The arithmetic itself | Prepared weights + activations + scratch → accumulator | IO, logging, locks, allocation in hot loop, dispatch policy | Owner (upstream may implement) |
| planner | Choose variant, tiles, scratch once per plan | Shape + density + ISA + policy → immutable plan + scratch size | Kernel internals, runtime mutation of a plan, unsupported ISA | Owner |
| executor | Run a plan within bounded resources | Plan + weights + input + output + workspace → result or typed error, optional receipt | Networking, daemon lifecycle, global mutable state, nested oversubscription | Owner |
| diagnostic | Report measured facts | Measured facts → report/receipt | Invented metrics, hot-path instrumentation, deciding pass/fail | Owner |
| external integration | Thin shell: CLI, framework binding, loader glue | Files/framework input → library calls → result/exit code | Being imported by the core; numerical decisions | Consumer |

Dependency direction: contract ← tensor ← codec/quantizer; kernel depends
only on typed tensor/prepared weights and workspace; planner chooses
independently of kernel internals; executor composes planner and kernel;
diagnostic consumes reports; external integration calls the public API,
never the inverse. No cycles, no Ports and Adapters, no `/src/Domain/`,
no empty scaffold modules (architecture draft; final placement subject
to P05 canon crosswalk and P06 conventions).

## Lifecycle and errors

The only lifecycle is the four phases; each phase's output is immutable
input to the next, so a prepared weight or a plan can be shared and
reused without revalidation.

1. **Validate** — shapes, strides, lengths, offsets, codes, scale
   metadata and resource caps are checked with checked arithmetic.
   Malformed input is a typed error, not a panic and not a silent
   fix-up.
2. **Prepare** — discrete weights become immutable prepared weights via
   the codec. Preparation cost is paid once, reported separately, and
   never hidden inside execution timing.
3. **Plan** — ISA is detected and verified (CPUID plus OS vector state)
   once; the planner picks a supported variant or the portable scalar
   fallback and states the scratch requirement. A plan never selects an
   instruction the host cannot execute.
4. **Execute** — borrowed input, exclusive mutable output and workspace.
   Deterministic writes; integer results exact. On failure the output
   is invalid unless an explicit atomic wrapper is defined; no fake
   zeros, no silent wrap/saturation/cast.

Error vocabulary (typed, exhaustive at the boundary): shape/layout,
dtype/format, invalid code, overflow, resource limit, unsupported ISA,
cancellation, worker failure. IO errors exist only in the external
layer. Allocation policy is explicit: no allocation in the hot loop,
bounded scratch declared by the plan, out-of-memory is a typed limit
error where the platform allows reporting it.

Versioning and compatibility:

- Packed formats carry an explicit version, canonical tails, invalid-code
  policy, endianness and scale metadata; unknown versions are rejected,
  never guessed. Format changes are breaking unless a reader for the old
  version is kept and tested.
- The public API is deliberate and small; internal visibility is
  restricted. Until E04 and a named first consumer, no API stability is
  promised to anyone, and the crate stays `publish = false`.
- Compatibility with upstream formats (GGUF TQ1_0/TQ2_0, I2_S) is a
  consumer/loader concern unless a future package admits a transcoder;
  E02/E03 showed neither upstream packing is byte-compatible with the
  E01 base3 codec, so no silent interchange is assumed.
- License posture is part of the boundary: Computing is not OSS, D08 is
  open, and NOTICE obligations of admitted upstream travel with any
  distribution (P03). The boundary must not be read as a license grant.

## What this document does not decide

- Adopt / contribute / extend / build / stop (E04), and therefore
  whether any component above is ever implemented by us.
- Product or crate name, delivery form, Rust MSRV/edition, PAQ-12
  qualification (no Rust PASS is claimed), precision/scales defaults,
  quality metric and thresholds, lab host availability.
- Any extension of owner GO beyond E01/E02-Quintrit/E03-BitNet.

## Open questions for the owner

- **Q1 First consumer.** Which program calls this first — own CLI, an
  existing framework (Candle/mistral.rs integration), or a benchmark
  harness only? The answer decides how small the public API can stay.
- **Q2 Delivery form.** Library embedded in the consumer, upstream
  contribution, or standalone artifact? Follows from E04, but the
  owner's preference should be recorded before P07 weighs criteria.
- **Q3 License D08.** Proprietary, permissive OSS, or dual? It gates
  which admitted upstream can be combined and how NOTICE travels.
- **Q4 Lab hardware.** Access or CPUID evidence for the Gold 6130 and
  E5-2680 v4 hosts; until then every lab performance statement stays
  BLOCKED (P01 C06).
- **Q5 Quality metric.** The metric and dataset behind the ≤1%
  degradation proposal (P01 C11), needed before any pentary or sparse
  quality claim can be tested.

## Consequence for the backlog

P04 drafted unblocks P05 (architecture governance crosswalk, depends
P04) and, with P05, P06 (Rust design conventions); P07 (preliminary
build/reuse decision) needs P02+P03+P04+P06. P08 (numerical API
contract) depends on P04 and can now be specified against this fence.
E04 remains `HOLD_OWNER_GO` and still waits on the rest of E02/E03.

## Scope reconciliation (2026-12-25)
The original CPU scope remains unchanged. [M3.G local GPU qualification](gpu-qualification.md) adds an isolated local GPU research lane, not a product runtime commitment.
