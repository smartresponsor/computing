# P09 Benchmark protocol pre-registration

Preserve this preregistered CPU matrix. [M3.G local GPU qualification](gpu-qualification.md) is an additive GPU protocol; cross-device comparisons require identical inputs, correctness, phase boundaries and separately reported transfer-inclusive latency.

Status: drafted 2026-12-20 (America/Chicago). Planning only. This
protocol authorizes no benchmark run, no lab access, and no code. It
does not confirm the P07 preliminary recommendation; the owner has
recorded the external review of P07 as an external check only, with
the decision later.

Dependency note: P09 depends on P08 (Numerical API contract) and P02.
Both are drafted. This protocol was registered provisional on P08;
**P08 was drafted and checked against this document on 2026-12-20**
(see the P09 cross-check in `docs/p08-numerical-api-contract.md`).
Scales, strides, aliasing, and output-validity rules are now frozen
by P08 (dense row-major only, unit scales for the registered
fixtures, output invalid on error), and the check required no change
to shapes, seeds, statistics, or accounting: the registration stands
unamended. Any future contract change that alters shapes, scales, or
semantics still requires this protocol to be amended and
re-registered *before* measuring, never after seeing results.

Purpose: fix, in advance, what will be measured, on which inputs,
with which denominators, so that a later number cannot be shaped by
choosing favourable shapes, seeds, repetitions, or accounting after
the fact. P07 kill criterion 1 and the ≥1.5x / ≤1% value bar are
only meaningful under a protocol registered before the runs.

## Workloads, explicitly identified

Different workloads are different claims. A result on one workload
says nothing about another, and receipts must name the workload.

1. **Decode-like GEMV** — B=1. Weight-streaming bound; the case
   where packing density and memory bandwidth dominate.
2. **Small-batch** — B=4. Transition between GEMV and GEMM.
3. **Prefill-like batched GEMM** — B=16 and B=64. Compute and
   weight-reuse bound; the case where a true batched kernel differs
   from per-token GEMV repeat. A per-token repeat must be labelled
   as such, never as a batched kernel.
4. **Cache-resident small** — weights fit in L2/L3. Separates kernel
   inner-loop cost from DRAM streaming.
5. **Rectangular projections** — M≫K (up-projection-like) and K≫M
   (down-projection-like), because square shapes hide tile and
   remainder effects.
6. **Cold start** — first call in a fresh process, including any
   lazy initialization, LUT build, and page faults. Reported
   separately from warm steady state; never averaged into it.
7. **Packing / preparation** — transcoding weights into a kernel's
   format, building LUTs, and any repack. A separate workload with
   its own time and memory, amortized only over a stated number of
   reuses (see Accounting).
8. **Model quality** — not a kernel workload. Exact integer parity
   against the oracle is correctness; quality degradation of a
   quantized model is a different measurement requiring an admitted
   model and an owner-approved metric (P07, ≤1% bar). Synthetic
   kernel timings license no quality claim.

Out of scope for this protocol: end-to-end token generation,
tokenizer, serving, and any workload needing model weights, which
remain unverified-excluded under P03.

## Preregistered shapes

Primary decision shapes (the ones the P07 value bar and kill
criteria are judged on). All are computable by both qualified
candidates: M is a multiple of 64 (Quintrit tile) and K a multiple
of 128 (BitNet I2_S block), so neither candidate needs padding the
other does not at kernel level. That does not imply admission by the
bounded integration prototype. After PR #25, S1, S2 and S8 fit its
current logical weight and term caps; S3/S4 exceed the work cap and
S5/S6/S7 exceed the weight cap (S7 also exceeds work). No shape is
deleted from this registration. A complete P09 decision run requires
qualified support for all primary shapes or an explicit prospective
protocol amendment before timing. See [current status](implementation-status.md).

| ID | Workload | B | M | K |
|---|---|---|---|---|
| S1 | decode-like | 1 | 4096 | 4096 |
| S2 | small-batch | 4 | 4096 | 4096 |
| S3 | prefill-like | 16 | 4096 | 4096 |
| S4 | prefill-like, large | 64 | 4096 | 4096 |
| S5 | rectangular M≫K | 1 | 11008 | 4096 |
| S6 | rectangular K≫M | 1 | 4096 | 11008 |
| S7 | rectangular batched | 16 | 11008 | 4096 |
| S8 | cache-resident | 1 | 1024 | 1024 |

S1 and S3 repeat the E02/E03 VM shapes so lab numbers are directly
comparable to the receipts. S5–S7 use LLM-projection-like dimensions
(4096 hidden, 11008 intermediate) without claiming any specific
model. S8 keeps weights near cache scale.

Secondary shapes (reported, not decision-bearing): B=2 and B=256 at
M=K=4096; M=K=8192 at B=1 and B=16 (DRAM-streaming); M=2048, K=2048
at B=1.

Exactness-only cases (never timed as comparable): tail K (999,
161), M not a multiple of the tile (20, 18, 1), K not a multiple of
128, extreme activations (all -128, all 127, alternating), all-zero
weights, all-zero activations, and each candidate's known
incompatible domain. Incompatible cases are named in the receipt,
not silently dropped and not padded into comparability.

Density axes: weight zero-rate 33% for primary timing (near the
ternary training regime and the E02/E03 fixture), with 0% and 80%
as secondary sensitivity points; 95% only for sparse-lane
exploration. The initial activation zero-rate field said 0%, while the primary
distribution below is uniform over the full signed INT8 domain
(including zero). These cannot both be literal. Before a decision run,
confirm the intended interpretation: no injected activation sparsity,
with the natural 1/256 zero probability of uniform INT8 (record observed
density). Do not silently exclude zero or relabel previous exploratory
runs. Sparse-activation claims need their own registration. Zero pattern is unstructured
random unless a structured pattern is named in advance.

## Inputs: identical, seeded, hashed

- One logical input per shape: int8 activations X[B,K] and ternary
  weights W[M,K] in {-1,0,1}, generated once from a fixed seed with
  a named generator (algorithm and version recorded), then
  transcoded into each candidate's format. Candidates never receive
  independently generated "equivalent" inputs.
- Seeds are registered here: primary seed `20261220`, sensitivity
  seeds `20261221`, `20261222`, and one held-out seed chosen by the
  owner or drawn after registration and recorded in the receipt
  before running. Screening may use the primary seed; confirmation
  of any decision-bearing claim uses a held-out seed.
- Activation distribution: uniform over full int8 range for primary
  timing (this is also the exactness-stressing case); a clipped,
  bell-shaped distribution as a named secondary fixture. Extreme
  constant activations are exactness-only.
- Every input is hashed (SHA-256 of the logical int8/ternary
  arrays) and the hash recorded in the receipt, so "same inputs" is
  checkable rather than asserted.
- Unit scales only, matching E02/E03. Group scales, per-channel
  scales, and pentary weights are separate workloads requiring P08
  semantics and their own registration; they are not smuggled into
  a ternary comparison.

## Correctness gate, before any timing

No kernel is timed until it passes exactness on the exact inputs
and shapes to be timed:

1. Element-for-element equality with the E01 i64 oracle on every
   primary and secondary shape, at every density point timed, for
   every thread count timed. Output hash recorded.
2. The known silent-failure modes are fenced by construction, not
   by hope: Quintrit's non-wide LUT path (saturates at full int8;
   E02: want 81280, got 48768) is excluded from any timed
   configuration, and the receipt states which path ran and how
   that was verified (dispatch query, symbol, or disassembly).
3. f32-output candidates are exact only while |result| < 2^24;
   shapes are checked against that bound in advance and any shape
   beyond it is incompatible, not approximate.
4. Sentinel checks for out-of-bounds writes on remainder shapes,
   as in E03.
5. A single mismatch invalidates the whole run for that candidate.
   There is no "mostly exact" timing category.

## Accounting: phases and denominators kept distinct

Each run reports these phases separately; a single blended number
is not a receipt:

- **Pack/transcode**: logical weights → candidate format.
- **Prepare**: LUT builds, repacks, workspace allocation, any
  per-call setup that is not the kernel.
- **Kernel**: the multiply itself, inputs already in format.
- **Epilogue**: scale application, activation-sum subtraction,
  output conversion — whatever the caller must still do.
- **End-to-end warm**: actual consumer-visible wall time per call or
  explicitly named finite group, including validation, conversions,
  allocation, transport, process startup/teardown and output handling
  wherever applicable. Separately priced phases must not double-count
  those costs. Group wall time divided by frame count is amortized
  throughput, not interactive single-request latency.
- **Cold**: fresh-process first call, all-in.

Amortization is stated, never assumed: packing cost is reported
raw and also amortized over 1, 16, and 256 reuses, so a format that
is expensive to pack and cheap to run (or the reverse) is visible.

Metric denominators are distinct and never conflated:

- **Time** (ms) is the primary metric. Ratios are ratios of times.
- **Dense-equivalent GOPS** = 2·B·M·K / time. A normalization for
  comparing shapes, not a hardware rate; the word "dense-equivalent"
  is mandatory wherever it appears.
- **Executed terms** = B · nnz(W) actually visited, reported when a
  kernel skips zeros, so sparse execution cannot borrow dense
  credit. Visited-nonzero rate and dense-equivalent rate are
  reported side by side, never substituted.
- **Hardware counters** (cycles, instructions, cache misses) where
  available, labelled as measured counters, not derived GOPS.
- **Memory** = packed weight bytes + scales/metadata + alignment
  padding + LUTs + workspace, measured from allocations, with
  effective bits/weight = 8 · total bytes / (M·K). Pure packing
  figures (1.6 vs 2 bits/weight, 20% smaller) are arithmetic, not
  memory measurements, and are labelled as such.
- **Energy**, only where a real counter exists (RAPL or external
  meter); unavailable energy is recorded as unavailable, never as
  zero and never estimated into a claim.

## Timing method

- Warmup: at least 5 calls and at least 200 ms per configuration,
  excluded from samples, reported as done.
- Repetitions: at least 31 timed samples for shapes under 1 ms,
  at least 15 for larger; each sample is one call, timed with a
  monotonic clock, with a checksum sink so the work cannot be
  optimized away.
- Order: candidates are interleaved in ABBA blocks within one
  session, so thermal or frequency drift hits both. Running all of
  candidate A then all of candidate B is not a decision-grade run.
- Statistics: median is the headline; p95, interquartile range or
  MAD, and the full raw sample list are recorded. Minimum is
  diagnostic only. Speedup is the ratio of medians, accompanied by
  the distribution of per-block paired ratios; a claim needs the
  paired ratios to support it, not only the medians.
- Drift sentinel: a fixed reference shape is re-run at the start,
  middle, and end of the session. If its median moves by more than
  5%, the session is invalid for decision purposes (see Invalid
  runs) and the cause is investigated before re-running.
- Screening vs confirmation: exploratory sweeps are labelled
  exploratory. Decision-bearing numbers come from a confirmation
  session on held-out seed inputs, run after the configuration is
  frozen.

## Threads, affinity, frequency, thermals

- Primary comparisons are single-threaded. Multithreaded results
  are a separate axis: 2, 4, 8, 16 physical cores, then full socket,
  then dual socket; SMT siblings are a named separate configuration,
  never silently counted as cores.
- Threads are pinned (affinity mask recorded), NUMA node recorded,
  migration checked where tooling allows. Unpinned multithreaded
  numbers are exploratory only.
- CPU frequency governor, turbo state, and measured frequency
  during the run are recorded. AVX-512 frequency behaviour is part
  of the result on Gold-class parts, not a nuisance to hide:
  AVX2 and AVX512 configurations on the same host are compared
  with their frequencies stated.
- Temperature and any throttling flags are recorded at session
  start/end where sensors are readable. A throttled session is
  invalid for decisions.
- Background load: the host is otherwise idle for decision runs;
  load average at start/end is recorded.

## Environment and provenance

Every receipt records: host identity and how it was verified
(CPUID model/stepping, flags actually present — AVX2, AVX512F/BW,
VBMI, VNNI named individually), core/socket topology, RAM size and
channel population if known, OS and kernel, compiler name/version
and full flags, upstream repository pins (full SHAs) and any local
patches, build profile, harness source hash, Computing git SHA,
input hashes and seeds, and the exact command lines. A binary built
elsewhere records where and how it was built and its hash; a
`-march=native` binary from another microarchitecture is not run on
lab hardware and called comparable.

## Anti-cherry-picking rules

- Shapes, seeds, densities, thread counts, and statistics in this
  document are the registration. Deviations are amendments:
  written, dated, and justified before the affected run, or the
  run is exploratory.
- All runs are retained, including failed, slow, and invalidated
  ones, with the reason. Deleting an inconvenient sample is
  falsification, not statistics; outlier handling, if any, is the
  median/IQR reporting above, applied uniformly.
- No shape, seed, or density may be dropped from a receipt because
  it looks bad. Incompatible cases are listed as incompatible with
  the reason.
- Tuning budget is agreed before measuring (P07 kill criterion 1):
  each candidate gets the same stated budget of configuration
  attempts, and attempts are logged.
- Comparisons state semantics differences next to the numbers
  (format density, K constraints, LUT inclusion, per-token repeat
  vs batched), as E02/E03 receipts do. A bare ratio without its
  semantics is not a claim this project makes.

## Invalid runs

A run is invalid for decision purposes, and must be re-run rather
than repaired in analysis, when: exactness fails or was not checked
on the timed configuration; the drift sentinel moves >5%; thermal
throttling is flagged; affinity was not applied in a multithreaded
decision run; the host was not idle; frequency state is unknown for
an AVX512 comparison; input hashes differ between candidates; or
the binary's provenance/flags are unrecorded. Invalid runs are
still recorded as invalid, with the cause.

## Evidence schema and receipt format

Each run produces a Markdown receipt in `docs/` (naming by package,
as in E02/E03) plus a machine-readable evidence record with at
least: `schema_version`, `protocol` (this document's git SHA),
`package_id`, `workload`, `shape` (B/M/K), `density`, `seed`,
`input_hash`, `output_hash`, `exactness` (pass/fail, oracle SHA),
`candidate` (name, pin, path/kernel actually run), `phases_ms`
(pack, prepare, kernel, epilogue, end-to-end, cold), `samples_ms`
(raw list), `median_ms`, `p95_ms`, `dispersion`, `threads`,
`affinity`, `numa_node`, `host` (CPUID, flags, topology), `os`,
`compiler` (name, version, flags), `frequency` (governor, turbo,
measured), `temperature`, `memory_bytes` (packed, metadata, LUT,
workspace, total, effective bits/weight), `dense_equivalent_gops`,
`executed_terms` where applicable, `energy` or `unavailable`,
`limitations`, `exit_status`, `timestamp`. Unknown fields are
recorded as unknown; unknown never equals PASS and never equals
zero.

## First application: Gold 6130, BitNet AVX2 vs Quintrit AVX2

The first decision-grade application this protocol is registered
for is the lab comparison the external review proposed and P07
requires: on a verified Gold 6130 host, BitNet I2_S AVX2 (the
speed baseline; true batched GEMM without VNNI) against Quintrit
wide AVX2 GEMV repeated per token (the Rust embedding candidate;
non-wide LUT fenced off), identical hashed inputs, packing
accounted separately, primary shapes S1–S8, single-threaded first.

What is needed from the owner before that run exists:

1. **Decision and authorization.** P07 confirmation is still
   pending and lab runs are beyond the E02/E03 GO extensions
   already recorded; a lab run needs its own owner GO naming the
   host and scope.
2. **Host access and verification.** Access to the Gold 6130 host
   (or CPUID/topology output from it) so the host is verified, not
   assumed; an otherwise-idle window for decision runs; permission
   to pin threads and read frequency/thermal sensors where
   available.
3. **Toolchain.** Per the external review, the Gold host has no
   Rust toolchain. Quintrit needs Rust ≥ 1.98 (edition 2024).
   Options, owner's choice: install a pinned Rust toolchain on the
   host, or build the harness elsewhere for the exact target
   (recorded compiler, flags, binary hash, glibc compatibility
   checked) and copy the binary. BitNet needs its C toolchain
   (gcc/cmake) on the host or the same prebuilt-with-provenance
   treatment. `-march=native` builds from other microarchitectures
   are excluded either way; BitNet is built AVX2-only as in E03.
4. **Held-out seed** selection, if the owner wants to draw it.

Until those exist, lab claims remain BLOCKED, VM numbers remain
ranking evidence only, and this protocol is a registration, not a
result.

## Acceptance check

- Different workloads explicitly identified: yes, eight named
  workloads with distinct claims.
- Metric denominators distinct: time primary; dense-equivalent
  GOPS, executed terms, hardware counters, memory, and energy
  defined separately and never substituted.
- Exact versus quality comparisons separated: exactness is a
  pre-timing gate against the E01 oracle; quality requires an
  admitted model and owner-approved metric, neither of which this
  protocol invents.
- Dependency P08: drafted and checked against this protocol
  2026-12-20; no amendment required, registration stands. This
  authorizes no run: owner decision, lab authorization, host access,
  and toolchain choices above remain open.
