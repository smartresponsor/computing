# P16 Planner and adaptive policy design

Historical CPU planner rules remain intact. [M3.G local GPU qualification](gpu-qualification.md) proposes a measured CPU/GPU crossover policy; explicit backend selection first, and CPU fallback. Network scheduling is deferred.

Status: planning only, drafted 2026-12-20 (America/Chicago) under owner
GO for this package. This document designs how a plan is chosen; it
authorizes no implementation, no measurements, no autotuning, and no
lab claims. The P07 recommendation remains preliminary and
unconfirmed, E04 and every E-package beyond the narrow authorizations
already recorded remain `HOLD_OWNER_GO`, and lab hardware remains
unverified (P11). Depends on P13 (representation), P14 (kernel
architecture), and P15 (executor); reads with P08 (numerical API
contract), P09 (benchmark protocol), and P10 (oracle verification).

The bounded prototypes merged in PR #16 (Quintrit), PR #19 (BitNet
through an isolated runner), PR #20 (exploratory backend screen),
PR #22 (reusable prepared weights), and PR #24 (finite BitNet session
amortizing worker startup), and PR #25 (bounded model-shaped projections)
are evidence about where costs sit, not a planner. PR #20's cloud-VM numbers in particular must never seed an
automatic choice for the owner's Xeon hosts: they were exploratory,
on different silicon, and P09 exists precisely to keep such numbers
from becoming policy. Where a prototype's `Auto` picks an accelerated
path on shape and CPU eligibility alone, that is a prototype
convenience, not this contract.

## The rule everything else serves

No adaptive selection without a measured break-even. A planner may
choose between eligible candidates only when a cost record measured
under P09, on a host whose verified fingerprint (P11) matches the
host the plan will run on, shows the chosen candidate cheaper than
the static baseline for this shape class by more than the record's
own noise margin. Absent that record, the planner does not guess,
does not interpolate from another machine, and does not learn at
runtime. It falls back to the conservative default below or to the
consumer's explicit choice.

Eligibility is never a cost question. A candidate enters the cost
comparison only after P14 dispatch rules admit it: ISA and OS
vector-state verified, shape restrictions satisfiable by canonical
padding (P13), accumulator bounds proven (P08), saturating paths
excluded by construction. A cheaper ineligible candidate does not
exist as far as the planner is concerned, and an explicit consumer
request for an ineligible candidate fails closed with a typed error,
exactly as in P15; it is never silently rerouted.

## Selection inputs

The planner is a pure function of declared inputs. It probes nothing
at plan time beyond what P14 dispatch already verified, reads no
clock, and consults no global state.

- **Problem**: alphabet (ternary/pentary), `B`, `M`, `K`, scale kind
  and group size (P08/P12), prepared-weight format and version (P13).
- **Sparsity, kept distinct**: weight sparsity is a property of the
  prepared weights, measured once at prepare time and recorded with
  them; activation sparsity is a property of one call's `X` and is
  unknown at plan time unless the consumer declares a bound. The two
  never merge into one "sparsity" number: a sparse-weight lane is
  chosen from the recorded weight density, a sparse-activation lane
  only from a consumer-declared activation bound, and a plan that
  assumed activation sparsity must verify actual input semantics at
  execution. If the bound is violated, use an explicitly admitted
  exact fallback or reject before computation; never omit nonzero
  terms. Sparsity assumptions affect cost, never semantics.
- **Host fingerprint**: the P11 machine report identity — CPU model
  and stepping, verified ISA flags, core/socket topology, memory
  configuration — as a recorded value, not a fresh probe. A plan is
  valid only for the fingerprint it was made under.
- **Resource budget**: the P15 budget — memory ceiling, total
  thread/process ceiling counting upstream internal parallelism and
  runner processes, aggregate concurrency. The planner may not
  propose a plan the budget forbids, however cheap.
- **Reuse horizon**: how many executions the prepared weights and
  plan are expected to serve, declared by the consumer (one-shot,
  session of N, unbounded). Amortization is computed against this
  declaration, not assumed infinite.
- **Consumer policy**: explicit backend choice, explicit thread
  count, or `Auto`. Explicit choices are honored within eligibility
  and budget; `Auto` is the only mode that consults cost records.

## Cost model: every phase priced, conversions included

The cost of a candidate plan is the sum of phase costs, each taken
from the cost record, none assumed zero:

```text
amortized_per_frame = one_time_prepare / reuse_horizon_frames
                    + session_fixed_cost / frames_per_session
                    + per_frame_validation_and_transport
                    + convert_in + convert_out
                    + kernel(B, M, K, threads, tiles)
                    + epilogue
```

- **Prepare** is packing/transcoding into the candidate's format
  (P13), including padding to its shape multiples. With reusable
  prepared weights (PR #22) it amortizes over the declared horizon;
  for a one-shot call it is charged in full, which is where dense
  formats most often lose honestly.
- **Conversions** are charged both ways: activation repacking,
  scale application, output widening, and any format translation
  between the consumer's representation and the candidate's.
  Acceptance requires conversions in the model; a candidate that
  wins only by leaving its conversion unpriced has not won.
- **Process costs** apply to isolated-runner backends: startup,
  transport of inputs and results, teardown. A finite session
  (PR #24) amortizes startup over its declared request bound and no
  further; the planner prices the session the consumer declared,
  not an imagined infinite one, and a plan may not extend a session
  past its bound to make the arithmetic prettier. Session fixed cost
  includes startup, teardown and one packed-weight transfer when
  applicable; frame-specific input/output transport and validation
  are counted separately. Reuse horizon and session length are
  measured in independent frames, not matrix rows or tokens.
  Phases must be measured as disjoint intervals; if only the full
  consumer wall time exists, use it directly without adding overlapping
  components or inferring transport by subtracting unrelated medians.
  A finite group's amortized throughput is not B=1 response latency.
  Cost comparisons require identical frame shape and workload semantics;
  B4 arithmetic and four independent B1 frames are different scenarios.
- **Kernel** cost is indexed by shape class, thread count, and tile
  shape from the cost record — measured, not modeled from peak
  FLOPS. Tile shapes come from the candidate's admitted set (P14);
  the planner selects among admitted tiles, it does not invent one.
- **Epilogue** is scale application and any correction term (for
  example an input-sum correction) the candidate's semantics need.

Memory is a constraint, not a term traded against time: prepared
bytes, scratch, and output must fit the P15 budget with metadata and
padding counted (P13). A candidate that does not fit is ineligible
for this budget, not merely expensive.

## Cost records and their provenance

A cost record is evidence, and carries its provenance or it does not
exist. Each record names: host fingerprint (P11), candidate identity
and upstream pin, shape class, thread count, tile shape, phase
medians with dispersion, the P09 session that produced them
(including invalidated attempts), input seed class, and date.
Records are immutable and versioned; a re-measurement creates a new
record, it does not edit the old one.

- A record applies only to its own fingerprint. A cloud-VM record
  (PR #20) may rank candidates for that VM; it says nothing about
  Gold 6130 or E5-2680 v4 and must not be extrapolated to them, not
  even as a tie-breaker.
- A record applies only inside its measured shape class. Outside it,
  the planner falls back rather than extrapolating a curve through
  unmeasured shapes.
- Break-even needs margin: the chosen candidate must beat the static
  baseline by more than the larger of the two records' dispersion
  and the P09 drift threshold. Inside the margin, the baseline
  wins; noise is not a policy.
- Stale records expire: a new upstream pin, a host change (firmware,
  memory population, kernel), or a format version bump invalidates
  records that name the old value. Expiry is by identity mismatch,
  never by the planner's judgment that numbers "probably still
  hold".

## Static baseline and conservative default

Until lab cost records exist, there is no adaptive selection at all.
The defaults are:

- `Auto` with no applicable cost record resolves to the scalar
  oracle path: exact on every host, no ISA assumptions, one thread.
  Slow and honest beats fast and guessed.
- An explicit consumer choice of an eligible accelerated backend is
  honored without a cost record — the consumer, not the planner,
  owns that decision — and the plan records that it was explicit.
- Thread count defaults to one (P15). More threads require either an
  explicit consumer choice within budget or a cost record showing
  the shape class actually scales on this fingerprint; core count
  alone is not evidence, and nested upstream parallelism counts
  against the same ceiling.
- Tiles default to the candidate's smallest admitted tile that
  satisfies shape restrictions; larger tiles are a measured choice,
  not a default.

## Tuning holdout

When lab measurement eventually happens under P09, shapes used to
fit or select policy are tuning shapes, and a disjoint holdout set
of shapes — declared before tuning begins — is reserved to check
that the policy generalizes. A policy that wins on tuning shapes and
loses on holdout is rejected, not re-tuned against the holdout; the
holdout then becomes tuning data only by declaring a new holdout
first. This mirrors P12's calibration/evaluation separation: data
that chose the policy cannot also certify it. Confirmatory runs use
the unseen seed P09 already requires.

## Plan cache and invalidation

A plan may be cached by the consumer as an immutable value (P15).
The planner itself keeps no cache and no global state; if a cache
exists it is consumer-owned and keyed by the full input tuple:
exact dimensions (or the plan's explicitly admitted B range),
alphabet, scale kind/group size, prepared format version and compatible
prepared weight identity, candidate/upstream pin, host fingerprint,
budget, reuse horizon, consumer policy, and cost-record version. Shape
class indexes cost evidence, not a license to reuse a dimension-specific
plan for another shape. Any key component changing —
including a cost record being superseded or expiring — is a
different plan, recomputed from inputs. A cached plan whose
fingerprint no longer matches the host is invalid and must not
execute; it fails closed rather than running a plan made for
another machine.

## Explainability and determinism

Every plan carries its explanation as data: the inputs, the eligible
candidates considered, each candidate's priced phases or the reason
it was ineligible, the cost records cited by identity, the margin
applied, and whether the outcome was explicit, measured, or default.
A consumer can therefore answer "why this backend, these threads,
this tile" from the plan alone, without rerunning anything, and a
reviewer can check the cited records exist and match the
fingerprint.

Planning is deterministic: identical inputs and identical cost-record
versions produce the identical plan and explanation, on any host,
in any process. Ties inside the margin resolve to the static
baseline, then to fewer threads, then to the candidate declared
first in the admission register (P03) — a written order, never hash
or iteration order. And per P15, the executed result is bit-identical
whatever plan was chosen; the planner trades only time and memory,
never semantics.

## Decision table

| Situation | Plan |
|---|---|
| Explicit eligible backend, within budget | That backend; explanation records explicit choice |
| Explicit ineligible backend or over budget | Typed error, fail closed; no silent reroute |
| `Auto`, applicable lab record, beats baseline beyond margin | Cheapest eligible candidate by full phase cost |
| `Auto`, record exists but inside margin | Static baseline |
| `Auto`, no record for this fingerprint/shape class | Scalar oracle, one thread |
| `Auto`, only cloud-VM or other-host records | Scalar oracle; foreign records are not evidence here |
| Threads not explicit, no scaling record | One thread |
| One-shot call, prepare cost dominates | Priced in full; dense-format candidates lose honestly |
| Session declared with bound N | Startup amortized over N, never beyond |
| Cached plan, fingerprint or record version changed | Invalid; replan from inputs |

## What this specification does not do

It does not implement a planner, measure anything, tune thresholds,
choose a backend or lane, confirm P07, or widen any prototype's
scope. It does not authorize runtime autotuning, online learning,
or benchmarking inside a consumer's process. The first real cost
records still wait on P11 host verification, owner permission naming
the machine, and P09 sessions on that machine; until then the future P16 `Auto` policy means scalar default. The
current prototype `Auto` still selects eligible Quintrit and otherwise
Oracle; explicit BitNet and explicit Quintrit remain the only comparison
choices. Aligning implementation with P16 requires a separate authorized
planner slice; this document does not change behavior.

## Acceptance check (backlog P16)

Selection inputs are declared and complete, with weight and
activation sparsity distinguished; cost components price prepare,
conversions both ways, process/session costs, kernel, and epilogue,
with memory as a budget constraint; the static baseline and
conservative default require no evidence and guess nothing; adaptive
selection requires a measured break-even beyond noise on a matching
host fingerprint, with cloud numbers explicitly excluded; tuning
and holdout shapes are separated before tuning; plan cache keys and
invalidation are by identity, including fingerprint and cost-record
version; every plan is explainable from its own data and planning
is deterministic. Planning only: no code, measurements, backend or
lane choice, or P07 confirmation.
