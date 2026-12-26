# P15 Executor design

Historical CPU executor design remains intact. [M3.G local GPU qualification](gpu-qualification.md) proposes explicit device residency and transfer boundaries; no implicit device selection, driver ownership or new runtime contract.

Status: planning only, drafted 2026-12-20 (America/Chicago) under owner
GO for this package. This document designs the executor lifecycle and
concurrency contract; it authorizes no implementation, no measurements,
and no lab claims. The P07 recommendation remains preliminary and
unconfirmed, E04 and every E-package beyond the narrow authorizations
already recorded remain `HOLD_OWNER_GO`, and lab hardware remains
unverified (P11). Depends on P14 (kernel architecture); reads with P04
(product boundary), P08 (numerical API contract), P09 (benchmark
protocol), P10 (oracle verification), and P13 (representation).

The bounded prototypes merged in PR #16 (Quintrit), PR #19 (BitNet
through an isolated runner), PR #20 (exploratory backend screen), and
PR #22 (immutable prepared-weight reuse for both accelerated paths)
plus PR #24 (finite noninteractive groups) and PR #25 (bounded model-shaped weight arrays) are evidence about integration costs, not the executor contract. In
particular, PR #20 showed preparation/packing and per-call process
transport can dominate whole-API time on a cloud VM, and PR #22
showed reuse removes the repeated packing while per-call BitNet
process transport remains; that is a reason to design reusable
prepared weights and explicit resource accounting, not a performance
claim and not permission to widen prototype scope. Where a prototype
combines prepared weights and plan into one executor-scoped value, or
refuses a zero batch the P08 contract admits, the contract in this
document and P08 governs the future executor; prototype restrictions
stay prototype restrictions until separately qualified.

## Lifecycle: four phases, immutable hand-offs

The only lifecycle is the P04 sequence. Each phase either returns an
immutable value the next phase consumes, or a typed error; no phase
silently repairs the previous phase's output.

1. **Validate.** Raw dimensions, lengths, weight kind, codes, scale
   form/count, format version, and consumer resource limits are
   checked with checked arithmetic. Output: validated shapes and
   limits, or a typed error (`InvalidWeight`, `InvalidCode`,
   `LengthMismatch`, `InnerDimensionMismatch`, `ShapeOverflow`,
   `InvalidScale`, `ResourceLimit`). Validation allocates no prepared
   weights, starts no threads or processes, and probes no ISA.
2. **Prepare.** Discrete weights become owned, immutable prepared
   weights in one explicit versioned format (P13), including scales,
   metadata, alignment padding, tile padding, and any lookup tables.
   Preparation cost and prepared bytes are reported separately (P09);
   they are never hidden inside execute timing. A prepared value is
   complete or it does not exist: partial preparation is dropped, not
   returned.
3. **Plan.** Shape class, prepared format version, weight kind, scale
   layout, probed ISA/OS vector state (P14), thread budget, scratch
   requirement, cancellation granularity, and backend/variant are
   fixed in one owned, immutable plan. Planning checks compatibility
   between prepared weights and variant *before* execute: tile
   multiples, accumulator/f32 bounds, scale-layout support, and
   upstream restrictions are absorbed by padding or variant choice,
   or returned as `UnsupportedShape` / `UnsupportedScaleLayout` /
   `UnsupportedIsa` / `ResourceLimit`. Changing variant, tiles,
   thread count, scratch size, or limits is a new plan, not mutation.
4. **Execute.** Borrowed activations `X`, shared prepared weights and
   plan, exclusive output, exclusive workspace/scratch, and an
   explicit cancellation handle go in; either the complete exact
   result `Y[B,M] = X[B,K] · W[M,K]^T` (plus the P08 scale epilogue
   where requested) or one typed error comes out. On any error the
   output contents are invalid and must not be read (P08): no partial
   success, no fake zeros, no rollback promise. A consumer needing
   atomicity double-buffers outside the executor.

Empty shapes keep P08 semantics through every phase: `B = 0` or
`M = 0` is an empty `Ok` after validation, `K = 0` is exact zeros,
and inconsistent zero shapes are the same typed errors as nonzero
shapes. Empty execution starts no workers.

## Ownership and buffer rules

| Value | Owner / borrow | Sharing rule |
|---|---|---|
| Activations `X` | Borrowed for one execute call | Read-only; not retained, not copied unless a plan-declared scratch transform requires it and counts the bytes |
| Prepared weights | Owned, immutable after prepare | Shareable across calls and threads (`Send + Sync`); lifetime independent of source weights |
| Plan | Owned, immutable after plan | Shareable across calls and threads when shape/format/ISA/limits match |
| Output `Y` | Exclusive mutable borrow per call | Must not alias `X`, prepared weights, or workspace; in-place execution is not admitted |
| Workspace / scratch | Exclusive mutable borrow or plan-allocated per call | Never shared between concurrent calls; contents are unspecified between calls and carry no state |
| Cancellation handle | Borrowed/shared read-only signal | May be set from another thread; setting it never mutates buffers directly |
| Diagnostics receipt | Owned value returned with the result | Facts only: variant, fallback reason, bytes, thread budget used; unknown is reported unknown, never zero |

Two concurrent executes sharing prepared weights and a plan are
conforming when outputs and workspaces are distinct and the aggregate
resource budget below is honoured. Sharing an output or workspace
between concurrent calls is a contract violation the type system
should make unrepresentable in Rust; any future FFI surface must
state and check the same rule (P08).

Scratch is sized by the plan and declared before execute. It may be
caller-provided or allocated once per execute/plan according to the
plan, but never allocated inside a hot loop, never grown mid-call,
and never retained as a hidden cache keyed by shape. If provided
scratch is too small or misaligned for the plan, execute fails before
writing output with `ResourceLimit` (or a length error naming
required vs actual); it does not fall back to a surprise allocation.

## Prepared-weight and plan reuse

Reuse is the intended pattern and the reason prepare/plan are separate
phases:

- Prepared weights may be reused for any number of executes, with
  different `B` and different activation values, as long as `M`, `K`,
  weight kind, scale layout, and format version match the plan.
- A plan may be reused for repeated executes of its shape class.
  Whether `B` is fixed by the plan or bounded by a plan-declared
  maximum is a planner decision (P16); either way the plan states it,
  and an out-of-class `B` is a typed error or a new plan, never a
  silent replan inside execute.
- Reuse never revalidates by trusting stale facts: compatibility is
  carried in the prepared/plan values themselves (format version,
  kind, shape, scale form), so checking it is O(1) metadata
  comparison, not a rescan of weights. Weight *values* are validated
  once at prepare; execute does not re-scan prepared bytes to
  rediscover invalid codes.
- There is no cache invalidation problem because there is no mutable
  cache: prepared weights and plans are immutable, carry explicit
  versions, and are dropped by their owner. A new format version,
  backend, ISA probe result, or limit set means new values. The
  executor keeps no global registry of prepared weights or plans.
- Transcoding between prepared formats (Computing canonical,
  Quintrit, BitNet I2_S, TQ) is an explicit prepare-side conversion
  through unpack/repack (P12/P13), with its cost and bytes reported;
  execute never transcodes silently.

## Resource budget

Every execute runs inside a budget the consumer can state and the
plan can check before allocation or worker startup:

- **Memory:** prepared bytes (reported at prepare, including scales,
  metadata, padding, LUTs), scratch bytes (reported at plan), output
  bytes, and any activation transform buffer. Limits are checked
  with checked arithmetic before allocation; exceeding one is
  `ResourceLimit` before partial allocation is presented as success.
  Pure packing ratios are not memory accounting (P08/P13).
- **Threads/processes:** one total concurrency budget per execute,
  stated in the plan as a maximum. The budget counts *all* workers
  the call can set running: executor threads, upstream internal
  parallelism (for example a rayon pool inside an admitted backend),
  and isolated runner processes. A backend whose internal parallelism
  cannot be bounded to the budget is run with that parallelism
  disabled, run single-threaded, or not selected; it is never allowed
  to oversubscribe behind the executor's back.
- **Aggregate concurrency:** when a consumer runs several executes at
  once, the sum of their budgets is the consumer's stated total. The
  executor does not guess machine size per call and does not spawn
  `available_parallelism` threads by default. Default is one thread
  (the calling thread) unless the plan explicitly budgets more.
- **Work bound:** shape-derived term counts and padded sizes are
  checked at validate/plan time, so a hostile or accidental shape
  fails as `ShapeOverflow`/`ResourceLimit` before it becomes an
  allocation or a multi-hour call. Any prototype admission limits
  remain prototype limits until separately qualified; raising them
  is not an executor detail.

Out-of-memory is a typed `ResourceLimit` where the platform allows
reporting it. Allocation failure on consumer-controlled sizes must
not become a panic; sizes are checked against limits before
allocation is attempted (P08).

## Concurrency model

- Parallelism is over disjoint `B`/`M` output tiles. Each output
  element has exactly one writer. `K` reduction for one output is
  owned by one worker, or split into a plan-fixed set of partials in
  disjoint scratch slots combined in a plan-fixed order. No atomics
  on result values, no shared mutable accumulator, no lock in a hot
  loop.
- Work distribution is decided by the plan (tile grid, maximum
  workers, cancellation granularity). Dynamic stealing, if ever
  admitted, may change *which* worker computes a tile but never the
  tile set, the partial-combination order, or the result; it needs
  its own measured justification under P09, because scheduling noise
  is a benchmark variable.
- **No nested oversubscription.** Executor workers do not call
  execute recursively, upstream backends do not spawn unbounded
  pools, and a consumer thread pool calling execute concurrently
  must divide its total budget across calls. The plan's thread
  maximum is a ceiling on the whole call tree, not per layer.
- **No global mutable state.** No global pool, no global plan/prepared
  cache, no global diagnostics counters that affect behaviour. ISA
  probe results are values carried by the plan (probed once per
  plan/process by the planner, P14), not mutable globals execute
  consults. Read-only constants are fine; anything that changes
  behaviour between calls must be an explicit input.
- Worker startup cost is part of execute cost and is reported as
  such in benchmark receipts (P09 phase separation). A plan that
  budgets workers for a shape too small to amortize them is a
  planner error P16 must avoid with measured break-evens, not an
  executor surprise.

### Pooling and NUMA decision

Decision for the first executor contract: **the library owns no
thread pool and makes no NUMA placement decisions.**

- No library-global pool: it would be global mutable state, would
  fight the consumer's own pool, and would make benchmark receipts
  depend on pool history. Parallel execute uses scoped workers
  bounded by the plan budget, or a consumer-supplied execution
  context whose budget the plan records; the exact Rust surface is
  an implementation proposal under P06, not settled here.
- No NUMA policy: no pinning, no first-touch placement strategy, no
  socket-aware tiling in v1. Prepared weights are ordinary owned
  memory; affinity is the consumer's/host's concern. Lab hosts are
  unverified (P11), so any NUMA claim now would be invented.
- Revisit only with evidence: a verified multi-socket lab host, a
  P09-registered workload showing placement or pooling changes the
  result beyond drift, and an owner decision. Until then, pooling
  and NUMA are recorded non-features, and receipts must state thread
  budget and affinity facts they actually controlled (PR #20 pinned
  one logical CPU and set rayon to one thread; that honesty is the
  model).

## Cancellation

- Cancellation is cooperative and checked at plan-declared safe
  points: before execute starts, between output tiles, and between
  bounded upstream chunks. A safe point is a place where stopping
  leaves no worker writing, no upstream call in flight, and no
  buffer in a state another call could observe.
- The plan bounds cancellation latency by bounding tile/chunk work:
  a single upstream call that cannot be interrupted must be small
  enough that waiting for it is acceptable, or the variant is not
  selectable for cancellable execution. The BitNet column fences introduced by PR #19 establish exactness
  bounds, not cooperative cancellation. The prototype has a 30-second
  child-process wait deadline and reaping, but no caller cancellation
  handle. A future cancellable executor must define safe points and
  count chunking overhead separately.
- For an isolated runner process, cancellation may terminate the
  child process, but only with reaping (no zombie/orphan workers),
  bounded wait, and the same invalid-output rule. Killing a process
  is not a substitute for safe points in in-process backends.
- Cancelled execution returns `Cancelled`, output invalid, workspace
  reusable for a later call (contents unspecified), prepared weights
  and plan unaffected. Cancellation is not an error in the inputs
  and does not poison reuse.
- Cancellation never races result publication: either execute
  completes and returns `Ok` with the full result, or it returns
  `Cancelled`/`WorkerFailure` with invalid output. There is no
  "mostly done" result.

## Errors, worker failure, and upstream panics

- The P08 typed error vocabulary is exhaustive at the boundary.
  Executor-raised errors are `ResourceLimit`, `Cancelled`,
  `WorkerFailure`, and compatibility errors detected at plan time
  (`UnsupportedShape`, `UnsupportedScaleLayout`, `UnsupportedIsa`).
  IO errors do not exist in the core; a runner-process transport
  failure surfaces as `WorkerFailure` with facts, not as a leaked
  OS error type.
- A worker thread that panics or a runner process that exits
  abnormally, returns malformed protocol data, or returns values
  outside the proven exact bound is `WorkerFailure`: remaining
  workers are stopped at safe points or joined, no partial result
  is presented, and prepared weights/plan remain reusable only if
  the failure cannot have mutated them (they are immutable, so a
  conforming design keeps them reusable; a backend that can mutate
  shared state is non-conforming).
- Upstream panics are prevented by prevalidation, not caught as a
  mechanism (P08): shape multiples, accumulator/f32 bounds, scale
  layouts, and forbidden saturating paths (Quintrit non-wide LUT)
  are checked or padded before the upstream call. `catch_unwind` is
  not the contract, because it does not exist under `panic = abort`.
  An upstream panic that nevertheless occurs is a defect in our
  prevalidation, reported as `WorkerFailure` at most, and recorded
  as a bug against the mapping, never documented behaviour.
- First error wins deterministically: if several workers fail, the
  reported error is chosen by a plan-fixed rule (lowest tile index,
  then error kind), not by whichever thread happened to finish
  first. Error *identity* is part of determinism even though output
  is invalid.
- Errors carry facts needed to act: required vs actual bytes/threads,
  tile/chunk where cancellation or failure stopped, backend/variant
  name. They do not carry pointers, addresses, or timing guesses.

## Determinism

Exact integer arithmetic makes determinism a construction property,
not a tolerance:

- `Y` is bit-identical for every thread count, tile grid, worker
  assignment, backend variant, and repetition, because every variant
  is defined as producing the E01 oracle output exactly (P14) and
  integer addition cannot round. A variant that cannot promise this
  is non-conforming, however fast.
- The scale epilogue is the only floating-point stage and is
  specified separately (P08/P12): each output element's scaled value
  is computed from its exact integer by the same formula regardless
  of which worker owns the tile, so thread count cannot change
  rounding. No cross-element floating reduction exists.
- Diagnostics may vary (timings, which worker ran a tile) and must
  be labelled as observations, not results. Anything presented as a
  result — output values, error identity, selected variant for a
  given plan — is deterministic.
- Verification follows P10: oracle equality across thread counts
  (including 1, odd counts, and more workers than tiles), repeated
  calls reusing prepared weights/plan, concurrent calls sharing
  prepared weights with distinct outputs/workspaces, cancellation at
  every safe point, and worker-failure injection. Verdicts are
  pass/fail/blocked/unknown; unknown never rounds up.

## What this specification does not do

- It writes no executor code, admits no thread-pool or async
  dependency, takes no measurements, and makes no performance or
  NUMA claim on any hardware.
- It does not confirm the P07 recommendation, choose a backend or
  lane, raise prototype admission limits, or authorize E04 or any
  E-package; those remain the owner's.
- It does not change the P08 contract, P13 format, or P14 dispatch
  rules. Planner/adaptive policy (which variant, how many threads,
  when parallelism pays) is P16; integration surfaces are P17.
- It does not promise an async API, a daemon, a service lifecycle,
  or cross-process prepared-weight sharing. Those are outside the
  P04 boundary until a named consumer requires them.

## Acceptance check (backlog P15)

- Immutable prepared `W`: specified, shareable, reusable, versioned,
  no revalidation rescan, no silent transcoding.
- Exclusive scratch and disjoint outputs: specified, with aliasing
  rules and one-writer-per-output tiling.
- Resource budget: memory, threads/processes including upstream
  internal parallelism, aggregate concurrency, and work bounds,
  checked before allocation/worker startup.
- Cancellation safe points: specified, with bounded upstream chunks,
  runner-process termination rules, and invalid-output semantics.
- Pooling/NUMA decision: recorded — no library pool, no NUMA policy
  in v1, revisit only on verified-host measured evidence.
- No global mutable state: specified, including no global caches or
  pools and probe results carried by the plan.
- No nested oversubscription: specified as a whole-call-tree ceiling
  counting executor, upstream, and runner workers.
- Deterministic exact outputs: specified across thread counts,
  variants, reuse, and concurrency, with deterministic error
  identity and P10 verification obligations.

Next package: P16, planner and adaptive policy design (selection
inputs, cost components, static baseline, measured break-even,
fallback, and cache invalidation), planning only.
