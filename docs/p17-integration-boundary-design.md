# P17 Integration boundary design

CPU integration and existing backend boundaries remain intact. [M3.G local GPU qualification](gpu-qualification.md) does not admit a device dependency, new runtime, remote execution API or public interface.

Status: planning only, drafted 2026-12-20 (America/Chicago) under owner
GO for this package. This document designs how a future Computing
library would be embedded; it authorizes no implementation, no new
crate, no binding, no CLI, and no publication. The P07 recommendation
remains preliminary and unconfirmed, the first consumer is still
unnamed (P04 Q1), the license decision D08 is still open, and every
E-package beyond the narrow authorizations already recorded remains
`HOLD_OWNER_GO`. Depends on P08 (numerical API contract), P15
(executor), and P02 (competitive inventory); reads with P03 (IP and
supply chain), P04 (product boundary), P13 (representation), and P16
(planner).

The bounded prototypes merged in PR #16 (Quintrit), PR #19 (BitNet
through an isolated runner), PR #22 (reusable prepared weights),
PR #24 (finite BitNet session), and PR #25 (model-shaped projection
qualification) are evidence that the contract can host admitted
backends. They are not an integration surface: nothing in them is a
promised API, a supported embedding, or a distribution form.

## The rule everything else serves

The library is independent from every shell. One numerical core —
validate, prepare, plan, execute under P08/P15/P16 — is embedded by
thin shells that own everything else: files, model loading,
tokenizer, graph, orchestration, networking, and business logic
(P04). A shell translates its world's values into typed library
values and translates results and typed errors back. It makes no
numerical decisions of its own, and the core never imports, names,
or detects a shell. If removing a shell changes any numerical
result, the boundary has already been violated.

Only typed values cross inward; only results, typed errors, plan
explanations (P16), and measured facts cross outward. No file
paths, sockets, environment variables, framework tensor objects, or
global state cross in either direction.

## Primary surface: a Rust consumer

The first and, until a named consumer says otherwise, only designed
surface is a Rust library consumed in-process:

- The consumer passes borrowed activation slices, discrete or
  prepared weights, scale metadata, a resource budget, and a policy
  (explicit backend or `Auto` per P16). It receives an owned result
  or a typed error. Ownership, aliasing, threading, cancellation,
  and output-validity rules are exactly P08/P15; the integration
  layer adds none and relaxes none.
- Prepared weights and plans are ordinary owned values the consumer
  may cache, share across threads, and drop. The library keeps no
  registry of them and no hidden cache keyed by shape.
- The public API stays deliberately small (P04/P06): the four
  phases, the error vocabulary, budget and policy types, and the
  plan explanation. Backend internals, upstream types, and runner
  protocols are not public, so an upstream pin change is not an API
  change.
- No async runtime is required or imposed. Execution is a blocking
  call with cooperative cancellation (P15); a consumer that wants
  async wraps the call on its own executor and owns that decision,
  including keeping library threads inside its budget.
- No stability is promised while D08 and the first consumer are
  open: `publish = false` stands, there is no crates.io release, no
  semver commitment, and no support claim. Version numbers in the
  tree are bookkeeping, not a compatibility promise to anyone.

## Candidate framework custom op

If a framework embedding is ever authorized, the candidate host is
Candle, per P02: a Rust ML framework with embeddable custom ops and
quantized GGUF types, MIT OR Apache-2.0 at the recorded pin. That
is a candidate, not a choice — P04 Q1 (first consumer) is the
owner's to answer, and Candle's CPU ternary execution was unverified
at the pin, so it is an integration host, never a kernel source.

A custom-op shell, in Candle or any successor, obeys three rules:

1. **Translation only.** Framework tensors are converted to typed
   slices with shape, layout, and dtype checked at the shell;
   strided or non-contiguous framework views are either materialized
   by the shell (cost charged to the shell, visible to P16 pricing)
   or rejected with a typed error. The core's dense row-major
   contract (P08) is not widened to fit a framework.
2. **No graph semantics.** The op is one numerical operation with
   declared inputs and outputs. Autograd, graph capture, device
   placement, and scheduling belong to the framework; Computing
   registers no graph pass, no fusion rule, and no runtime. A
   framework that cannot express the op without those is not a
   host, however popular.
3. **Errors stay typed.** Library errors map to the framework's
   error type with the variant identity preserved in the message;
   framework errors (device, allocation, graph) never enter the
   library vocabulary. An upstream backend panic is prevented by
   prevalidation (P08), not caught at the shell.

tract and mistral.rs are deferred as hosts: both are runtimes whose
scope duplicates P04 non-goals (P02). They may become consumers
later by the same translation rules; nothing in this design is
shaped around them, and no ONNX, NNEF, or serving surface is
designed here.

## CLI as a thin shell

A command-line tool, if ever authorized, is a consumer like any
other, in a separate crate or binary target that depends on the
library and is never depended on by it:

- The CLI owns argument parsing, file reading, format loading,
  output writing, logging, and exit codes. It calls the same public
  API a Rust consumer calls; there is no CLI-only numerical path,
  no CLI-only backend, and no flag that changes semantics.
- Inputs are explicit files or stdin the user named; the CLI
  downloads nothing, bundles no weights, and vouches for no model.
  A weights file is untrusted input: it is size-capped before
  reading, parsed by the shell, and validated by the library like
  any other typed values. Malformed files are shell errors with a
  clear message, never a panic and never a guessed repair.
- Exit codes are a stable, documented mapping of the error
  vocabulary: success, usage error, input/format error, numerical
  contract error, resource limit, cancellation. The mapping is
  append-only once published; scripts may rely on the code, never
  on message wording.
- Diagnostics go to stderr, results to stdout or the named output
  file, and machine-readable output (plan explanation, measured
  facts) is opt-in JSON with its own version field. The CLI invents
  no metrics: unknown is reported as unknown (P04).

## Format loading stays outside

Model files and their formats — GGUF and peers, TQ1_0/TQ2_0,
BitNet I2_S files — are read by the consumer's loader, not the core
(P04, P08). The boundary is:

- A loader produces discrete weights, scale metadata with its
  recorded method (P12), and provenance (source, pin or hash,
  license identity) as typed values. Weights without provenance
  and P03 admission do not cross; all model weights remain
  `unverified-excluded` until admitted, and a loader must not
  launder that status by converting the format.
- Transcoding between an upstream packing and a Computing prepared
  format (P13) is an explicit, priced prepare step through discrete
  weights — unpack, validate, repack — never a byte reinterpretation
  and never silent. Changing scale or alphabet in transit is
  requantization with new loss (P12) and must be named as such.
- Prepared weights are an in-memory contract, not a disk format
  (P08). If serialization is ever admitted it gets its own
  versioned specification; until then a shell that persists prepared
  bytes does so at its own risk, outside any compatibility promise.

## Optional Python, explicitly deferred FFI

Python is optional and deferred. If it ever exists, it is a shell
over the same core for experiments and calibration, owning array
conversion (with copies priced and visible), the GIL/threading
interaction with the P15 budget, and error translation to
exceptions that preserve variant identity. It is not a second
implementation, and no numerical behaviour may exist in Python that
does not exist in the core.

A C ABI is explicitly deferred, not designed. The triggers that
would reopen it are a named non-Rust consumer, an owner decision on
D08 and distribution form, and a stability commitment worth
keeping. Until then there is no header, no `extern "C"` surface,
and no ABI version. If it is ever designed, it must state and check
the P08 aliasing and lifetime rules that Rust borrowing enforces
for free, expose opaque handles for prepared weights and plans with
explicit destroy functions, return error codes from the same
vocabulary without unwinding across the boundary, and version the
ABI separately from the API and the prepared format. Designing it
speculatively now would freeze exactly the decisions that are
still open.

## Feature flags select backends, not semantics

Backend selection at build time is by Cargo features in the
consuming build, with these rules:

- The scalar oracle path is always compiled in. It is the semantic
  reference and the `Auto` default until lab cost records exist
  (P16); no feature combination may remove it.
- Each admitted accelerated backend is its own opt-in feature
  (for example a Quintrit feature, a BitNet-runner feature), off by
  default, pulling exactly its P03-admitted dependency at its pin
  and nothing else. Enabling a feature adds an eligible candidate
  for explicit choice; it does not change `Auto`, does not change
  any result, and does not admit new material — admission is a P03
  register change, never a feature flag.
- Features are additive and order-independent: enabling two
  backends yields both candidates under the same planner rules, and
  no feature changes another backend's behaviour, the error
  vocabulary, or the prepared format.
- A build with no backend features is a complete, conforming
  library. A consumer that enables a backend owns its obligations:
  NOTICE travel, pin updates, and the resource budget its internal
  threads or runner processes consume (P15).

## Versioning: three separate axes

API version, prepared-format version, and (if it ever exists) ABI
version move independently and are never conflated:

- **API**: no promise while `publish = false` and D08 is open.
  After a distribution decision, breaking changes bump the major
  version, the error vocabulary is append-only within a major
  version, and removed variants are breaking changes, not cleanup.
- **Prepared format**: explicit version in every prepared value
  (P08/P13); unknown versions are rejected, never guessed; a format
  change is breaking unless a reader for the old version is kept
  and tested against the oracle (P10).
- **Shell surfaces**: CLI flags and exit codes, framework op
  signatures, and JSON diagnostics each carry their own version or
  append-only rule, so a shell can evolve without implying a core
  change and vice versa.

## Licenses stay distinct

Four different things carry four different terms, and no document,
flag, or shell may blur them:

- **Computing itself**: not OSS, D08 open, `publish = false`. This
  design grants no license and implies none; embedding the library
  in a distributed product waits on the owner's D08 decision.
- **Admitted upstream backends**: Quintrit core Apache-2.0 plus
  NOTICE, BitNet/ggml MIT, both admitted-with-obligations at pins
  (P03). Their notices travel with any distribution that includes
  them, feature by feature.
- **Framework hosts**: Candle MIT OR Apache-2.0 at the P02 pin, and
  likewise for any successor. A host's license covers the host; it
  neither licenses Computing nor is licensed by it, and combining
  them in one binary is a distribution question for D08, not an
  integration detail.
- **Model weights**: terms per checkpoint, currently all
  `unverified-excluded` (P03). A permissive framework or backend
  license says nothing about weights loaded through it.

## Compatibility matrix

| Surface | Status | Owns | Core dependency | Promise |
|---|---|---|---|---|
| Rust library consumer | Designed, primary | Files, models, orchestration | None (core is the library) | None while D08/Q1 open |
| Candle custom op | Candidate host (P02), not chosen | Graph, devices, tensors | Shell depends on core | None; CPU ternary unverified at pin |
| tract / mistral.rs | Deferred runtime consumers | Runtime, serving | Shell depends on core | None; duplicates non-goals |
| CLI thin shell | Designed, not authorized | Args, files, exit codes | Binary depends on core | Exit-code mapping append-only if built |
| Format loader / transcoder | Consumer-owned | GGUF/peers, provenance | Produces typed values only | No byte compatibility assumed |
| Python shell | Optional, deferred | Array conversion, GIL | Shell depends on core | None |
| C ABI / FFI | Explicitly deferred | Handles, error codes | Would wrap core | No header, no ABI version |
| Graph runtime / server | Non-goal (P04) | — | — | Will not be built here |

## What this specification does not do

It does not implement a shell, choose the first consumer, pick a
framework, design a C ABI or Python binding, admit a format or a
model, decide D08, confirm P07, or widen any prototype's scope.
The next decisions it waits on are the owner's: Q1 first consumer,
Q2 delivery form, and Q3 license, in whatever order the owner
takes them; until then the library boundary above is the whole
integration story and `publish = false` stands.

## Acceptance check (backlog P17)

The library is independent from every shell, with only typed values
crossing inward and results, typed errors, explanations, and
measured facts crossing outward; the Rust consumer surface is
primary and adds no rules beyond P08/P15; Candle is named the
candidate framework custom-op host from P02 without being chosen,
under translation-only, no-graph-semantics, typed-error rules, with
tract and mistral.rs deferred as runtime duplicates of non-goals;
the CLI is a thin shell owning files and exit codes with no
CLI-only numerical path; format loading and transcoding stay
consumer-owned with provenance and P03 admission intact; Python is
optional and deferred and the C ABI is explicitly deferred with
named reopening triggers; backend feature flags are opt-in,
additive, and semantics-neutral with the scalar path always present;
API, prepared-format, and shell versions move on separate axes; and
Computing, backend, framework, and weights licenses are kept
distinct with D08 open and no publication claimed. Planning only:
no code, binding, CLI, consumer choice, or P07 confirmation.
