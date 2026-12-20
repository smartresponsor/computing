# P05 — Architecture governance crosswalk

Status: drafted 2026-12-19 (America/Chicago). Package P05, milestone M0,
task RUST-13, authorization `planning_only`, depends P04. Deliverable:
canon crosswalk + proposal. Acceptance per backlog: no new IDs, no PASS
claims, paired PAQ prerequisite explicit.

This document maps the owner's governance system onto Computing as it
stands today: which owner rules already shape this repository, where the
evidence is, what is not yet enforced by any executable check, and what
would have to happen before anyone may claim a qualified Rust profile.
It creates no rule IDs, duplicates no canon text, and does not extend
any owner GO on code.

## Sources read, pinned

Read on GitHub 2026-12-19, sequentially:

| Repository | HEAD at read | What was read |
|---|---|---|
| `smartresponsor/computing` | `3555777a21802adb3412d8b18462dee1d80b3a3e` | `docs/governance.md`, `architecture.md`, `qualification.md`, `p04-product-boundary.md`, `backlog.json`, `Cargo.toml`, `src/` layout |
| `smartresponsor/canonizating` | `cf926cc158cc7365bafecd16e5158b95e48937c4` | README; the four Common rule documents under `.canonization/Governance/Architecture/Rule/Common/`; PAQ master issue #9 |
| `smartresponsor/gating` | `33757c64f41134917aaab95c16d6f55814004d31` | `docs/canon-rule-contract.md`; PAQ Phase A issue #26 |
| `smartresponsor/inspecting` | `95c7b12ff69d1620f7b8c3667960166a9e11c784` | README (boundary, analyzers, advisory status) |

The triad, as each repository states it: Canonization owns normative
owner rules; Gating executes them as deterministic pass/fail; Inspecting
detects advisory quality smells that do not need to become canon.

## The four mapped rules

All four are Common normative documents in canonizating, each with
independent executable mirrors in gating for PHP, Python, TypeScript
and JavaScript. None has a Rust mirror: the gating canon-rule contract
lists admitted profiles Common, PHP, Python, TypeScript, JavaScript
and NodeJS, and states "Rust remains deferred."

- **Canon001 — technical role comes first.** Inside the source root,
  the first semantic token names the technical role; business context
  follows. A role may be a terminal module instead of a directory; no
  artificial classes or empty folders.
- **Canon004 — subject follows technical role.** A real subject may
  follow the role directly; no mandatory intermediate direction or
  depth. `Operation`/`Operations` directory tokens are prohibited
  without exception in production source paths.
- **Canon006 — one dominant technical role.** Name and location
  express one dominant role; a first-class role is not hidden inside a
  generic bucket; compound names only when the compound responsibility
  is real and evidenced.
- **Canon019 — no alternative layer taxonomy.** No
  Domain/Application/Infrastructure or Port/Adapter/Adaptor layer roots
  competing with the role-first topology; the words may appear deeper
  as genuine context.

## Crosswalk: rule → Computing today

| Rule | What it requires of Computing | Already true here, with evidence | Not yet enforced | Check that would close it |
|---|---|---|---|---|
| Canon001 | Role-first source topology; roles as directories or terminal modules; no empty placeholder folders | `src/` is flat role modules: `contract.rs`, `tensor.rs`, `codec.rs`, `kernel.rs`, plus structural `lib.rs`. Architecture doc declares role-first candidate modules (contract, tensor, quantizer, codec, kernel, planner, executor, diagnostic) and forbids empty scaffold. No subject-first tree exists. | No executable check knows this vocabulary: `contract`/`tensor`/`codec`/`kernel` are not in any admitted profile's role catalog, and there is no Rust profile to run. A future subject-first directory would fail nothing today. | Future Rust profile fixture: declared source root `src/`, role vocabulary = the architecture role list, path-only check mirroring Canon001 semantics (known role first passes; known role hidden behind unknown token fails; unknown first token warns for review). Until then: native review against this table at PR time. |
| Canon004 | Subject only after role; no `Operation(s)` directory at any depth in production paths | No `Operation`/`Operations` directory exists; no subject directories at all yet — the tree is one level of role modules. P04 boundary matrix keeps subject vocabulary (ternary/pentary, ISA variants) in terminal names and documents, not in directory levels. | The unconditional Operation-token prohibition is not machine-checked for Rust paths. | Same future fixture family: path-only scan of `src/**/*.rs` directory tokens for `operation(s)` case-insensitively — this part needs no role vocabulary and could be a native check today (see proposal). |
| Canon006 | One dominant role per module; no hiding a first-class role in a generic bucket; compound names only with evidenced compound responsibility | Each current module owns one role: `contract` = validated weight types and errors, `tensor` = shaped inputs, `codec` = packing, `kernel` = exact scalar operation. No `service`/`utils`/`common` bucket exists. `lib.rs` re-exports only. | No AST/name check exists for Rust; role drift (e.g. planning logic growing inside `kernel.rs`) would be caught only by review or by tests failing. | Future fixture: module-name role-token ordering and root-conflict checks in the style of the Python/TS Canon006 rules, using a Rust parser (syn) without executing consumer code — as already sketched in `technical-workstreams.md`. Advisory size/cohesion signals belong to Inspecting, not to this gate. |
| Canon019 | No Domain/Application/Infrastructure/Port/Adapter layer roots | Satisfied by construction and by explicit prohibition: architecture doc says "No empty scaffold, Ports and Adapters, /src/Domain/"; P04 keeps files/models/network outside the core without naming a layer for them. No such directory exists, empty or otherwise. | Not machine-checked; an empty `src/domain/` added tomorrow would fail nothing. | Path-only check of direct children of `src/` against the six forbidden words, singular/plural, case-insensitive, including empty directories — native-checkable today, formalized later as the Rust Canon019 fixture. |

Reading of the table: Computing currently complies with all four rules
by construction and by documented prohibition, but compliance is
**evidenced by inspection, not by an executable gate**. That is the
honest state, and this document does not upgrade it to a PASS.

## Gating and Inspecting, as they apply here

- **Gating** today can execute nothing against this repository: there
  is no Rust profile, no `.gating` consumer configuration here, and
  the canon-rule contract forbids inventing one ad hoc — a profile is
  admitted with its language-specific checks and fixtures ready, rule
  sets stay intact until then, and no duplicate Canon ID may be
  assigned merely to change the parser. Computing therefore does not
  claim gate coverage it does not have.
- **Inspecting** is advisory by design and currently ships PHP,
  Python, TypeScript and JavaScript analyzers; no Rust analyzer is
  claimed in its README. The quality concerns that would map here —
  module size, cohesion, typed boundaries, tooling hygiene — are
  presently covered natively (below) and by review. If a Rust
  inspecting analyzer appears, its findings stay advisory: they do
  not become canon and do not block merges by themselves.
- Owner decisions remain the override path, as already practiced:
  OD-2026-12-19-E01/E02/E03 in `docs/owner-decisions.md` record where
  the owner explicitly went beyond the planning HOLD, narrowly and in
  writing. That mechanism, not silent drift, is how this repository
  stays inside the owner's system while the Rust profile is deferred.

## PAQ-12 and the paired prerequisite, explicitly

Per `docs/governance.md`: "Rust profile reserved in PAQ-12; paired
Phase A #418/#419 prerequisite." Per `technical-workstreams.md`:
PAQ-5/#418 and PAQ-6/#419 remain open, Phase A parity comes before
Phase B language expansion, and the Rust milestone is reserved until
native scope exists. The public anchors checked for this crosswalk:
canonizating issue #9 (PAQ master, open; Phase A structural
decomposition M0–M5, Phase B blocked until Phase A accepted) and
gating issue #26 (PAQ Phase A executable decomposition, open). A
code search for `PAQ-12` across the organization returned no
documents on 2026-12-19; the reservation lives in Computing's own
governance documents and the owner's issue system, so this crosswalk
records it as stated there and does not invent its contents.

What must happen before a Rust profile may be called qualified:

1. Phase A parity is accepted in the canonizating/gating pair
   (lossless decomposition, no dropped or weakened rules, orphan and
   duplicate detection, paired version/pin and rollback).
2. The paired PAQ prerequisites (#418/#419) close, and PAQ-12 admits
   a Rust profile with its own checks and positive/negative fixtures
   — the backlog package for that is explicitly "only after PAQ
   paired baseline."
3. The four rules above gain independent Rust executable mirrors
   under the existing Canon IDs (no new IDs), with declared source
   roots, evidence contracts and calibration fixtures, reviewed as
   governance changes in those repositories — not from Computing.

Until all three hold, the following are prohibited in this
repository, and have been observed so far: claiming Rust PASS or
canon compliance as a checked fact; assigning or duplicating Canon
IDs; presenting native tooling results (fmt/clippy/tests) as canon
evidence; and mutating the governance repositories from Computing
work.

## Native checks: what actually runs today

These are commodity native tools, declared in `docs/governance.md`
and `docs/qualification.md`; they are evidence of code hygiene and
correctness, not of canon qualification.

| Check | State on 2026-12-19 | Evidence |
|---|---|---|
| `cargo fmt --check` | clean | run locally for this crosswalk |
| `cargo clippy --all-targets -- -D warnings` (all + pedantic lints declared in `Cargo.toml`) | clean | run locally for this crosswalk |
| `cargo test` | 12 passed | E01 oracle tests, incl. exhaustive codec round-trips |
| `unsafe_code = "forbid"` | enforced by lint in `Cargo.toml` | E01 crate has no unsafe |
| Dependencies | zero external dependencies; `publish = false`; no license field (D08 open) | `Cargo.toml`, P03 register |
| `cargo audit` / `cargo deny`, fuzz, Miri, SBOM/NOTICE | named in governance/qualification docs, **not yet run** | no receipts exist; do not claim them |

## Proposal

Minimal, inside current authorizations; nothing here extends the GO
on code or pre-decides E04.

1. **Keep the native set as the only executable bar for now** —
   fmt, clippy with warnings denied, tests — and run it on every PR
   that touches code, recording the result in the PR description as
   native evidence, never as canon PASS.
2. **Add two path-only native checks when code next changes** (they
   need no profile and mirror existing rule semantics without
   claiming the rules): no `operation(s)` directory token under
   `src/` (Canon004's unconditional part), and no forbidden layer
   directory directly under `src/` (Canon019). A few lines of shell
   or a test; if they ever conflict with an admitted Rust profile,
   the profile replaces them.
3. **Prepare profile fixtures as documents, not code**: for each of
   Canon001/004/006/019, a short positive/negative path list drawn
   from this repository's real layout (e.g. `src/kernel.rs` positive;
   `src/domain/kernel.rs`, `src/kernel/operation/run.rs`,
   `src/service/kernel.rs` negative), kept in this document's
   successor or the P06 conventions package, ready to hand to PAQ-12
   when it opens. Fixtures are proposals until canon approves them.
4. **Declare the role vocabulary once** in P06 (Rust design
   conventions): contract, tensor, quantizer, codec, kernel,
   planner, executor, diagnostic — singular snake_case, terminal
   modules allowed, no empty directories — so a future Canon001/006
   Rust mirror has an explicit catalog to check against instead of
   guessing.
5. **Revisit this crosswalk at two moments**: when PAQ Phase A is
   accepted, and at E04, since adopt/extend outcomes change which
   parts of the tree are ours to govern (upstream code is governed by
   P03 admission, not by canon topology).

## Open questions for the owner

- Q1: Is the architecture role list (contract/tensor/quantizer/
  codec/kernel/planner/executor/diagnostic) the vocabulary a future
  Rust Canon001/006 mirror should recognize, or should some roles be
  renamed to the platform's existing catalog?
- Q2: Should the two path-only native checks (proposal 2) be added
  now as a test, or wait for the profile so there is exactly one
  enforcement point?
- Q3: Where should profile fixture proposals live until PAQ-12
  opens — here in Computing, or as an issue in gating/canonizating?
- Q4: PAQ-12's own definition is not in public code search; if it
  lives in the owner's issue system, a link from `docs/governance.md`
  would make this crosswalk auditable end to end.
