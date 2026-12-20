# P06 — Rust design conventions

Status: drafted 2026-12-20 (America/Chicago). Package P06, milestone M0,
task RUST-14, authorization `planning_only`, depends P04 + P05.
Deliverable: architecture spec + ADRs. Acceptance per backlog: no Ports
and Adapters, no `/src/Domain/`, no scaffold; **proposed until canon
approved**.

These conventions are a proposal inside this repository. They are not
canon-approved, they do not claim a qualified Rust profile (PAQ-12
remains deferred, P05), and they do not extend any owner GO on code:
E01/E02/E03 were authorized separately, everything else remains
`HOLD_OWNER_GO`. Where a convention below already holds in the E01
crate, that is stated as evidence, not as a PASS.

## Role-first modules and the dependency DAG

The role vocabulary is declared once, here, as P05 proposed:
`contract`, `tensor`, `quantizer`, `codec`, `kernel`, `planner`,
`executor`, `diagnostic` — singular snake_case, terminal modules
allowed, no empty directories, no subject-first tree, no
`operation(s)` directory token, no Domain/Application/Infrastructure/
Port/Adapter layer roots (Canon001/004/006/019 as mapped in P05).

A role becomes a file only when it has a real responsibility with code
behind it. Today that is `contract`, `tensor`, `codec`, `kernel` plus
structural `lib.rs`. `quantizer`, `planner`, `executor`, `diagnostic`
are reserved names, not scaffold: creating them empty, or with
placeholder types, is prohibited. Subject vocabulary (ternary, pentary,
ISA variants, format names) lives in terminal type/function names
inside a role, never in directory levels above the role.

Dependencies point toward the mathematical contracts and never cycle:

```text
contract  ←  tensor  ←  codec
                    ←  quantizer
contract + tensor/prepared weights  ←  kernel
contract + shape/density/ISA facts  ←  planner
planner + kernel + tensor           ←  executor
measured facts from any phase       ←  diagnostic
public API                          ←  external integration (outside crate)
```

Rules that follow from the DAG:

- `contract` depends on nothing else in the crate: validated value
  types, shapes, limits and the error vocabulary only, no IO and no
  allocation policy.
- `tensor` builds checked views on `contract`; it does not know codec
  packing or kernel internals.
- `codec` (lossless) and `quantizer` (lossy, optional, separately
  gated) consume discrete weights; neither selects kernels.
- `kernel` receives prepared weights, activations and scratch and
  returns accumulators. No IO, logging, locks, allocation in the hot
  loop, or dispatch policy. Upstream kernels admitted in P03 sit
  behind this contract; they do not become a parallel module tree.
- `planner` chooses variant, tiles and scratch once per plan from
  shape/density/ISA facts, without reaching into kernel internals,
  and never selects an instruction the host cannot execute.
- `executor` is the only role that composes planner + kernel and owns
  bounded resources, exclusive scratch and deterministic writes.
- `diagnostic` consumes measured facts and reports them; it never
  invents metrics and never decides pass/fail.
- Nothing in the crate imports a CLI, framework, benchmark, filesystem
  or network. Benchmarks and qualification harnesses live outside the
  library (`qualification/`, `tests/`, `benches/` if ever admitted)
  and consume the public API like any consumer.

A new module, or a new dependency edge between existing modules, is a
design change: it is proposed in the PR description against this DAG,
not introduced silently. If a responsibility does not fit a declared
role, that is evidence for a vocabulary discussion with the owner
(P05 Q1), not for a generic bucket (`utils`, `common`, `service`,
`helpers` are prohibited names).

## Visibility

- Default is private. `pub` is a deliberate API decision, recorded
  because the public surface is the contract a consumer compiles
  against; until E04 and a named first consumer (P04 Q1) no stability
  is promised, and the crate stays `publish = false`.
- `pub(crate)` is the normal width for cross-module internals, as in
  E01 (`check_len`, row accessors). `pub(super)` for a parent module's
  private helpers. `pub(in path)` only with a stated reason.
- Fields of validated types are private; construction goes through a
  checked constructor or `TryFrom`, so an invalid value is
  unrepresentable (E01 `Ternary`/`Pentary`, shaped tensor views).
  Accessors expose values, not mutable internals.
- `lib.rs` is structural: module declarations, crate documentation,
  lint attributes and a small deliberate re-export list. It contains
  no logic. Re-exporting a type is part of the public API decision,
  not a convenience.
- No `#[doc(hidden)]` public items as a back door for tests or
  harnesses; tests use the public API, or `#[cfg(test)]` internals
  inside the owning module.

## Traits

Traits are admitted only where a real second implementation, a real
consumer boundary, or a standard-library contract exists:

- Standard traits where semantics match exactly: `TryFrom` for
  validated construction, `Display`/`std::error::Error` for the error
  vocabulary, `Clone`/`Copy`/`Debug`/`PartialEq` where the value
  semantics are genuinely that simple. `Default` only where a neutral
  value is mathematically defined (e.g. zero weight), never as a
  silent fallback for malformed input.
- No trait per module, no repository/service-style trait layer, and no
  trait whose only implementation is the production type plus a mock.
  That is Ports and Adapters under another name and is prohibited.
- Kernel variation is selected by the planner as data (an immutable
  plan naming a variant), with static dispatch in inner loops.
  `dyn Trait` is not used in hot paths; if a future consumer boundary
  genuinely needs dynamic dispatch, it is proposed with measurements
  and stays outside the kernel loop.
- Generics are used where they remove real duplication without hiding
  the numeric contract (e.g. over weight level), and monomorphization
  cost is part of the proposal. A generic parameter that exists only
  for hypothetical future formats is scaffold and is rejected.
- Sealed traits are preferred for closed vocabularies the crate owns
  (formats, ISA variants), so downstream code cannot invent variants
  the planner has not validated.

## Errors

- One typed, exhaustive error vocabulary at the boundary, owned by
  `contract`: shape/layout, dtype/format, invalid code, overflow,
  resource limit, unsupported ISA, cancellation, worker failure
  (P04). IO errors exist only in the external layer and are never
  wrapped into the core error type.
- Malformed input is a typed error, never a panic, never a silent
  fix-up, wrap, saturation or cast. All size, stride, offset and
  accumulation arithmetic is checked; overflow is reported or widened
  by contract, as in the E01 i64 oracle.
- `panic!`, `unwrap`, `expect` and indexing that can fail are
  prohibited on any path reachable from consumer input. They are
  admissible only where the invariant is proven by construction in
  the same function and a comment states the proof; tests may use
  them freely. E01 currently needs none on input paths.
- Errors carry the facts needed to act (expected vs actual, the
  offending code, the limit), not formatted prose alone; `Display`
  renders those facts. No error is swallowed into a default value.
- On failure, output is invalid unless an explicit atomic wrapper is
  defined; no fake zeros. Cancellation and worker failure are errors,
  not partial success, unless a future contract says otherwise.
- Allocation policy is explicit: no allocation in the hot loop,
  scratch size declared by the plan, out-of-memory reported as a
  typed limit error where the platform allows it.

## Unsafe policy

- Default: `#![forbid(unsafe_code)]` at the crate root, as in E01,
  with the lint also declared in `Cargo.toml`. Removing or relaxing
  it is an owner-level design decision, not a PR detail.
- The only anticipated exception is future SIMD kernel leaves. Each
  such leaf must arrive with: a safe wrapper that validates shapes,
  bounds, alignment, aliasing and accumulator range before the unsafe
  block; runtime ISA and OS vector-state verification done once in
  the planner, never assumed; a portable scalar fallback with
  identical semantics; and tests proving elementwise equality against
  the E01 i64 oracle across tails, extrema and densities, plus Miri
  or sanitizers where applicable. The unsafe block is the smallest
  intrinsic sequence that does the work, with a `// SAFETY:` comment
  naming every invariant the wrapper established.
- Unsafe is never used for convenience: no unchecked indexing to
  silence the borrow checker outside a measured kernel leaf, no
  transmute-based layout tricks without a format contract, no FFI
  without a P03 admission entry for the foreign code.
- Upstream unsafe (e.g. Quintrit's SIMD leaves, E02) stays upstream:
  it enters only through P03 admission at a pin, behind the kernel
  contract, and its presence does not relax this crate's policy.

## Naming

- Modules and files: singular snake_case role names from the declared
  vocabulary. Types: UpperCamelCase nouns naming the value
  (`TernaryWeights`, `Activations`). Functions: snake_case verbs or
  verb phrases (`gemm_ternary`, `pack_pentary`). Constants:
  SCREAMING_SNAKE_CASE with units or bounds in the name where relevant.
- Names state the numeric contract where ambiguity is possible:
  weight level (ternary/pentary), activation type, accumulator type,
  packed vs prepared. A name must not claim more than the code proves
  (no `fast_`, `exact_` only where oracle equality is tested).
- No abbreviations that hide a role or a unit; `B`, `M`, `K` are
  admitted only as the documented shape symbols of
  `Y[B,M] = X[B,K] · W[M,K]^T`, spelled out at first use in each
  module's documentation.
- Error variants name the failure, not the caller. Test names state
  the case and the expected outcome.

## Tooling, edition and MSRV

Native checks are the only executable bar today (P05); they are
evidence of hygiene and correctness, never of canon qualification:

- `cargo fmt --check`, `cargo clippy --all-targets -- -D warnings`
  with `all` + `pedantic` lints declared in `Cargo.toml`, and
  `cargo test` run on every PR that touches code, results recorded in
  the PR description. A lint is silenced only with a scoped
  `#[allow(...)]` and a stated reason; crate-wide allows need owner
  approval.
- `cargo audit` / `cargo deny`, fuzzing, Miri and SBOM/NOTICE are
  named in governance/qualification documents but have not been run;
  they become conventions only with a receipt, not by assertion.
  Any future dependency enters through the P03 allowlist (permissive
  SPDX, pinned version and hash, canonical upstream, NOTICE travels,
  full transitive closure audited) in the same PR that adds it.
- Edition: the crate is edition 2021 and stays there until a consumer
  or an admitted dependency forces a move. Quintrit at its pin
  requires MSRV 1.98 / edition 2024 (E02); that is a property of that
  upstream, not a reason to raise this crate's floor. If E04 adopts
  Quintrit as a dependency, the edition/MSRV consequence is decided
  explicitly in that decision, with the lab toolchain reality stated.
- MSRV: no MSRV is promised to anyone while `publish = false` and no
  consumer is named. The working toolchain is recorded in receipts
  (1.100.1 for E01–E03 work); a declared `rust-version` is added only
  when a consumer exists to promise it to, and then it is tested, not
  aspirational.
- `Cargo.lock` is committed. Toolchain, flags and lock hash are part
  of qualification evidence (`docs/qualification.md`), and a lockfile
  change is reviewed as a supply-chain change.

## ADR: single crate versus workspace

Decision (proposed): **one library crate** — today `computing-oracle`,
name not frozen (P04) — with role-first modules inside it, plus
non-library artifacts outside it (`tests/`, `qualification/`
harnesses). No workspace, no member crates, no path-dependency graph.

Rationale: there is exactly one consumer-facing contract, one numeric
core and zero external dependencies; splitting now would manufacture
boundaries before E04 decides whether the kernels are ours, upstream,
or both, and would invite the layer taxonomy Canon019 prohibits.
Module privacy plus the DAG above gives the same encapsulation a
crate split would, at review cost only.

Revisit triggers — any one reopens this ADR with evidence:

1. A second deliverable with a different consumer or release cadence
   (e.g. a CLI shell, a framework binding) that must not compile into
   the core.
2. An admitted upstream dependency whose edition/MSRV or unsafe
   surface must be quarantined behind a separate crate boundary.
3. Compile-time or feature-flag pressure measured, not guessed:
   mutually exclusive kernel features that cannot coexist in one
   crate without harming consumers.
4. PAQ-12 qualification, if the admitted Rust profile prescribes a
   workspace topology; canon approval outranks this proposal.

Until a trigger fires, proposals to split are rejected as scaffold.

## What this document does not decide

- Canon approval of any convention above, PAQ-12 qualification, or a
  Rust PASS claim.
- Adopt / extend / build / stop (E04), crate name, first consumer,
  delivery form, license D08, or any extension of owner GO on code.
- Whether the two path-only native checks proposed in P05 are added;
  that remains owner question P05 Q2.

## Open questions for the owner

- Q1: Is the declared role vocabulary final for a future Rust canon
  mirror, or should roles be renamed to the platform catalog (P05 Q1)?
- Q2: When SIMD leaves are first proposed, is per-leaf owner approval
  required, or is the wrapper-plus-oracle-test contract above enough?
- Q3: If E04 adopts Quintrit, is edition 2024 / MSRV 1.98 acceptable
  for this crate, or must upstream stay behind a process/FFI boundary?

## Consequence for the backlog

P06 drafted completes the P04+P05+P06 chain that P07 (preliminary
build/reuse decision) depends on, together with P02+P03. P07 can now
weigh adopt/extend/build/stop against a stated boundary, governance
crosswalk and these conventions. E04 remains `HOLD_OWNER_GO`.
