# E28 — Local GPU correctness qualification: exact scope

Status: scope recorded 2026-12-25 (America/Chicago); execution
permission amendment recorded 2026-12-26. **Bounded experiment.**
Baseline: master `cdd7fb5a8223c2ede949ac7325eb6554998e8b5d`
(PR #30, M3.G GPU qualification documentation, merged).
Package E28, milestone M3.G, task RUST-24, depends E01.

The owner authorized recording this scope on 2026-12-25 22:36 CST.
On 2026-12-26 00:19 CST the owner confirmed in chat that permission
to execute E28 had already been given through Vikunja or another
tool: "Разрешение было, запишем его" ("The permission existed;
record it"). The repository reference is Vikunja task #539 (also
cited as RUST-24). The original date and exact wording of that
permission are not present in the repository documents and are not
reconstructed here. The recorded decision is
`OD-2026-12-26-E28` in [owner decisions](owner-decisions.md); E28 is
therefore `in_progress` in `docs/backlog.json`.

That permission covers the bounded E28 experiment in this scope,
including the historical 2026-12-25 21:30 CST runs published in
draft PR #31 and the custom PTX experimental path they used. This
is an explicit departure from this scope's original
"admitted existing interface only" wording. It does not extend to
E29, E30, a product GPU backend, or production use. Further live
runs remain bound by §3 and §6: owner-named access route and time
window, confirmed limits, stop conditions, and no credentials
through chat.

Inputs: [M3.G GPU qualification](gpu-qualification.md),
[owner decisions](owner-decisions.md) `OD-2026-12-25-GPU-DIRECTION`,
[P08 numerical API contract](p08-numerical-api-contract.md),
[P09 benchmark protocol](p09-benchmark-protocol.md),
[P10 oracle verification plan](p10-oracle-verification-plan.md),
[P11 lab and host plan](p11-lab-hardware-plan.md),
[P18 real-model validation design](p18-real-model-validation-design.md),
[implementation status](implementation-status.md).

## 1. Questions E28 must answer

E28 is a correctness and host-safety qualification, nothing else.
It answers exactly three questions, each with a P10 verdict
(`PASS` / `FAIL` / `BLOCKED` / `UNKNOWN`):

1. **Exactness.** Does the candidate GPU path compute
   `Y[B,M] = X[B,K] · W[M,K]^T` element-for-element equal to the
   independent E01 i64 oracle, for ternary `{-1,0,1}` and pentary
   `{-2,-1,0,1,2}` weights and full-range signed INT8 activations
   `-128..=127`, on every case in §5 — with no silent saturation,
   wrap, rounding, cast, dropped tail, or changed weight meaning?
2. **Host safety.** Can those bounded jobs run on this specific
   laptop without new driver/kernel errors, thermal stop,
   throttling, freeze, or SSH instability, inside the preregistered
   time, memory, and temperature limits of §6?
3. **Repeatability and cleanup.** Are repeated runs bit-identical,
   are device allocations released, and does the device return to
   its pre-run idle state (memory, utilization, temperature trend)
   after the session?

A `PASS` on all three qualifies only this host, this driver, this
candidate interface at its recorded pin, and these shapes. It is
not a speedup claim, not a model result, and not permission for
E29/E30.

## 2. Host and starting evidence

- Host: HP Spectre x360 (Ubuntu), NVIDIA GeForce GTX 1650 Mobile,
  4096 MiB VRAM, PCI bus `0000:01:00.0`, as recorded in
  [gpu-qualification.md](gpu-qualification.md).
- Starting evidence (owner SSH, 2026-12-25): NVIDIA-SMI/KMD
  620.73.04, reported CUDA UMD 13.5; NVML snapshot 56 °C,
  11 W / 35 W, 6 MiB occupied, 0% utilization, Xorg holding 4 MiB;
  CUDA smoke test returned sentinel 42 with transfer integrity
  PASS; reported H2D 6.13 GB/s, D2D 47.84 GB/s, D2H 6.24 GB/s.
- That smoke test is a **starting point, not a result**: no raw
  repeat data, no full workload receipt, not decision-grade, and
  the prior freeze/power/thermal history is explicitly unresolved.
  E28 must not cite the smoke numbers as performance evidence.
- Historical authorized experiment (2026-12-25 21:30 CST, draft
  PR #31): unpacked and packed custom PTX paths ran 16 and 25
  small cases respectively and matched the CPU values, with
  temperatures around 44–45 °C. Independent review then found a
  P0 defect in the historical Python harness (JIT log-buffer sizes
  passed as pointers instead of numbers), so those runs are an
  **observation, not a qualification**: exactness on small shapes
  was observed, host safety was not proven, and the historical
  harness must not be run again. The corrected candidate in
  PR #31 has CPU/mock tests only; its live mode is disabled.
- Host identity in receipts follows P11: owner-chosen alias is
  acceptable; credentials, tokens, private keys, and access
  material never appear in chat or in the repository.

## 3. Preconditions before any execution

All of the following must hold before the first GPU job. Missing
any one is `BLOCKED`, not a reason to improvise:

1. **Recorded execution permission and a named live window.**
   Permission is recorded as `OD-2026-12-26-E28`. Before any
   further live run, the owner names the access route and the
   date/time window for that run and confirms the §6 limits as
   numbers (proposals in §6/§12 do not self-confirm).
2. **Named candidate path.** The exact CUDA path to be used, with
   version/pin, license, and provenance recorded before the run,
   per P03 admission rules. Under `OD-2026-12-26-E28` the custom
   PTX experimental path from draft PR #31 is inside this bounded
   experiment, as an explicit departure from the original
   "admitted existing interface only" wording. That departure is
   E28-only: it admits no product backend and does not authorize
   E29/E30. The corrected candidate, not the quarantined
   historical harness, is the only path eligible for further live
   runs, and only after its identity and accumulation proof are
   recorded.
3. **Accumulation proof on paper first.** How the candidate
   accumulates (integer widths, tile bounds, widening points) is
   written down and checked against the P08 bounds before running:
   `|Y| <= 128*K` ternary, `<= 256*K` pentary; narrower partials
   only with a proven bound and widening to i64 before it can be
   crossed; `f32` only as exact-integer transport where every
   value and partial satisfies `|value| <= 2^24`
   (`K <= 131072` ternary, `K <= 65536` pentary), with checked
   conversion back. Saturating intermediate arithmetic at any tile
   size is disqualifying by construction, before any run.
4. **Read-only preflight receipt** (Stage 0, §5): OS/kernel,
   driver and CUDA versions, device capability/compute capability,
   VRAM total/free, temperature, power draw/limit, utilization,
   persistence/ECC state if readable, existing GPU processes,
   recent Xid/PCIe/ACPI errors in logs, power source (AC/battery),
   and free host RAM/disk for artifacts. Preflight changes no
   device permissions, driver, or system configuration.
5. **Idle window.** No other GPU workload during the session
   except the pre-existing display server; background load is
   recorded at start and end (P09/P11). If the host cannot be
   made idle, exactness rows may still run but host-safety and
   repeatability verdicts are `UNKNOWN`, and the receipt says so.
6. **Abort path rehearsed.** How a running job is stopped
   (timeout kill of the harness process only), who can power-cycle
   or physically reach the laptop if SSH is lost, and the explicit
   rule that a lost session ends E28 for that day — no blind
   retries against a possibly hung device.

## 4. Operation semantics under test

- Exact integer core only, per P08: dense row-major `X[B,K]` i8
  full range including `-128`, `W[M,K]` ternary or pentary (never
  mixed in one call), `Y[B,M]` exact i64 semantics. `B=1` is GEMV,
  `B>1` is GEMM; a per-token repeat must produce identical `Y`.
- Unit scales only. Scales, quantization, calibration, and the
  scaled epilogue are outside E28 (P12/P18 own them). No model
  weights, no tokenizer, no real-model claim of any kind.
- Zero-length policy per P08: `B=0` or `M=0` gives empty `Y`;
  `K=0` with `B,M>0` gives exact zeros; inconsistent shapes are
  typed errors, validated before any device work. If the
  candidate interface cannot express an empty shape, the harness
  must refuse it explicitly with a typed error before launch —
  silently skipping or crashing is `FAIL`.
- Invalid inputs are refused before launch: weight values outside
  the alphabet, invalid packed codes (ternary codes 243..=255,
  pentary codes 125..=255 if a packed format is used), length
  mismatch, inner-dimension mismatch, shape-product overflow.
  Unsupported shapes/operations must be explicit typed refusals,
  never silent fallback to a different semantics. A CPU fallback
  inside E28, if used to produce a comparison value, is the
  oracle — it must never be reported as a GPU result.
- Output validity: on any error, timeout, or abort, the whole
  result is invalid; there is no partial `Ok`. Sentinel regions
  around output buffers are checked for out-of-bounds writes on
  every tail shape (P09/P10).

## 5. Test matrix and staged escalation

Inputs are generated once per case from recorded seeds, hashed
(SHA-256 of the logical arrays, P09), and the same logical arrays
feed the oracle and the candidate. The oracle is the E01 i64
crate; where P10's independent Python reference exists by then,
golden vectors are cross-checked in both. Candidate-specific
packing is the adapter's job; the oracle never sees a packed
format.

Execution escalates in stages. A stage starts only if the
previous stage finished with no stop condition (§6) triggered
and temperature back within the confirmed band of the preflight
idle reading.

- **Stage 0 — preflight (read-only).** §3.4 inventory; no GPU
  compute job. Verdict recorded even if later stages never run.
- **Stage 1 — golden and tiny cases.** P10 golden vectors G1–G8
  adapted to the candidate path (ternary GEMV, pentary extremes,
  batched `-128`, saturation regression expecting `81280` where
  the fenced Quintrit path returned `48768`, shape tails, empty
  shapes; G4 group-scale partials only insofar as partials stay
  exact — scales themselves are out of scope). Exhaustive small
  cases where enumeration is feasible: all ternary/pentary weight
  tuples at small `K`, all 256 activation values at `K=1`,
  exhaustive codec round-trips if a packed format is used.
- **Stage 2 — edge and tail shapes.** `B/M/K` around
  1, 2, 3, 5, 7, 31/32/33, 63/64/65, 127/128/129, 255/256/257,
  including non-multiples of every plausible tile; all-`127`,
  all-`-128`, alternating extrema at `K=640` and `K=4096`
  (saturation/overflow stress); all-zero `X`, all-zero `W`,
  ~90% zero weights; seeded random full-range cases at the P09
  primary seed `20261220`; batch-independence (each batched row
  equals its `B=1` row), sign symmetry, split-K additivity, and
  padding neutrality checks from P10.
- **Stage 3 — larger shapes and repeats.** At most the existing
  synthetic projection shapes already used on CPU
  (`1024x1024`, `2560x2560`, `6912x2560`, `2560x6912`) at `B=1`
  and one small batch (`B=4`), exactness only — timings, if
  recorded at all, are labelled exploratory and are not E29
  evidence. Every Stage 2/3 case repeats at least the confirmed
  repeat count (§12 proposal: 3) with bit-identical output hash
  required. Accumulation-bound rows beyond feasible allocation
  are verified by the §3.3 proof plus boundary logic, and the
  receipt says so; claiming a run that did not happen is a
  harness `FAIL` (P10).

Any single element mismatch, sentinel damage, inexact `Ok`,
untyped crash, or unidentifiable execution path is `FAIL` for
that configuration and stops escalation. The minimal
counterexample (smallest `B/M/K`, then sparsest inputs) is
recorded; re-running until it passes, widening a tolerance, or
dropping the shape/seed is prohibited (P10).

## 6. Host-safety limits and stop conditions

Numeric limits must be confirmed by the owner in the execution
GO. The values below are **proposals**, chosen conservatively
against the 2026-12-25 snapshot (56 °C idle, 35 W limit), not
measured facts about this laptop's cooling envelope:

| Limit | Proposal (owner to confirm) |
|---|---|
| Session wall clock, first GPU job to last | <= 30 minutes |
| Single job timeout (harness kill) | <= 60 seconds |
| Device memory allocated by E28 at any time | <= 1 GiB of 4096 MiB |
| GPU temperature stop | >= 80 °C at any sample |
| Temperature sampling | at least every 1 s during jobs, raw series kept |
| Sustained rise stop | >= 15 °C above preflight idle, still rising at stage end |
| Power source | AC adapter connected; no battery-only runs |
| Concurrent GPU work | none beyond pre-existing display server |

Stop the session immediately, record the cause, and do not
resume that day on any of: new Xid, PCIe, or ACPI errors;
thermal-throttle or power-cap flags; temperature at/over the
confirmed stop; fan/thermal behaviour the owner judges abnormal;
SSH instability or freeze; allocation failure; driver reset;
unexpected device-memory growth after cleanup; or owner abort
for any reason. There is no uncontrolled burn-in and no
sustained-load soak in E28; if stability under sustained load is
to be tested at all, it needs its own scope and limits.

No root, no permission changes, no driver replacement, no VM,
no persistence-mode or clock/power-limit changes, no production
activation. If preflight shows the candidate interface needs any
of those, E28 is `BLOCKED` pending a separate owner decision.

## 7. Verdicts

Per P10 vocabulary, applied per question in §1 and per stage:

- `PASS` — ran as scoped, every element matched, no stop
  condition, evidence complete.
- `FAIL` — ran and mismatched, crashed, wrote out of bounds,
  returned inexact `Ok`, breached a confirmed limit, or produced
  a host error/thermal stop.
- `BLOCKED` — a named prerequisite is missing (execution GO,
  admitted interface, access route, idle window, confirmed
  limits).
- `UNKNOWN` — not run, skipped, timed out without verdict, or
  evidence incomplete.

`BLOCKED`/`UNKNOWN` never round up to `PASS` and are never
omitted from the receipt. Overall E28 `PASS` requires all three
§1 questions `PASS`; a host-safety `FAIL` overrides exactness
`PASS` rows for any go/no-go use, and the CPU path remains the
retained baseline in every non-`PASS` outcome.

## 8. Artifacts and raw evidence

The execution PR (future, under the execution GO) commits:

- Receipt `docs/e28-gpu-correctness-receipt.md`: host alias,
  date/timezone, collector, execution-GO reference, candidate
  interface name/version/pin/license, accumulation proof summary,
  per-stage and per-question verdicts, confirmed limits and
  observed maxima (temperature, power, VRAM, durations), stop
  conditions triggered or explicitly none, limitations, and what
  remains `UNKNOWN`.
- Machine-readable evidence (JSON) per case: shape, alphabet,
  seed, generator, input hash, output hash, oracle identity/SHA,
  candidate path actually run and how that was verified, repeat
  count and per-repeat hashes, verdict, exit status, timestamps.
- Raw logs: preflight output, `nvidia-smi`/NVML samples before,
  during (temperature/power/utilization/memory series), and
  after; kernel/driver log excerpts around the session window
  (Xid/PCIe/ACPI lines, or explicitly none); harness stdout/stderr
  per stage; allocation/cleanup accounting showing device memory
  returned to the pre-run level.
- Exact commands and environment: harness source hash, Computing
  git SHA, compiler/toolchain versions and flags if anything is
  built, and where it was built. A binary built elsewhere records
  provenance and SHA-256, verified on the host before running
  (P11 route rules).
- Failures retained with the same completeness as passes
  (P09 anti-cherry-picking, P18 reporting rule). No sample,
  shape, or log is deleted for looking bad.

## 9. Access route

Access is by a route the owner controls and names in the
execution GO: owner-run commands with returned output, or the
owner's existing SSH/VPN/jump-host arrangement with the scope
named. Passwords, tokens, and private keys never travel through
chat and are never committed. Bootstrap access to CUDA is checked
without changing device permissions; owner SSH is the
demonstrated path (gpu-qualification.md). The harness runs as an
unprivileged user in a scratch directory; nothing is installed
system-wide and no service is created without a separate decision.

## 10. Out of scope

- E29 CPU-vs-GPU comparison, crossover, prepared device weights,
  and any speedup/latency/energy claim.
- E30 adaptive selection, planner changes, automatic dispatch,
  public API, and any product custom CUDA kernel. The E28 custom
  PTX path above is an experimental qualification artifact only.
- Distributed/cluster execution with the R730xd, VMs, network
  transport, and aggregate-VRAM reasoning.
- Real models, model weights, tokenizer, quality metrics (P18
  gates remain closed), quantization/scales beyond unit scale.
- CPU lab qualification (R730xd/R740xd inventory and P09
  decision runs), P19 economic validation, license decision
  D08, PAQ-12/Rust PASS claims, release, and production use.
- Sustained-load/burn-in stability proof; E28 bounds jobs so
  that question stays explicitly open.

## 11. Acceptance criteria for the execution receipt

E28 execution is complete (whatever the verdicts) when the
receipt shows, measurably:

1. Every §5 case either ran with element-for-element oracle
   comparison and recorded input/output hashes, or carries an
   explicit `BLOCKED`/`UNKNOWN`/`FAIL` row with reason — no
   silent omissions.
2. Saturation regression and extrema rows exact, or the path
   fenced/`FAIL` with the minimal counterexample recorded.
3. Confirmed §6 limits stated before the run and observed maxima
   reported against them; every stop condition either triggered
   (with log evidence and session end) or explicitly absent.
4. Repeat hashes bit-identical at the confirmed repeat count, or
   divergence recorded as `FAIL`.
5. Device memory and utilization returned to pre-run levels
   after cleanup, shown by before/after samples.
6. Candidate path identity verified and recorded; an
   unidentifiable path is `UNKNOWN`, never timed or claimed.
7. No claim beyond §1: no speedup, model, cluster, or production
   statement anywhere in the receipt.

## 12. Open owner questions (with proposals)

These need owner answers in or before the execution GO; the
proposals are starting points, not facts:

1. Temperature stop and session length — proposal §6
   (80 °C, 30 min, 60 s/job, 1 GiB VRAM cap). Confirm or tighten?
2. Access route and window — owner-run output, or granted SSH
   scope, and on what date/time with the laptop on AC power and
   physically reachable if it hangs?
3. Candidate path identity — the corrected custom PTX candidate's
   exact source hash/pin, toolchain, and license/provenance record
   for the exact integer path, before any further live run.
4. Repeat count and Stage 3 size — proposal: 3 repeats, Stage 3
   capped at the four existing projection shapes at `B=1`/`B=4`.
5. Pentary in the first session — proposal: yes for Stage 1/2
   exactness (small shapes), since the oracle already covers it;
   ternary-only first session is also acceptable if the owner
   prefers a shorter thermal footprint, with pentary rows then
   recorded `UNKNOWN`, not passed.

## 13. Further live-run confirmation template

Execution permission is recorded in `OD-2026-12-26-E28`. Before a
further live run, the owner confirms the run-specific facts:

> E28 live run on the HP Spectre x360 / GTX 1650 Mobile, access
> via <route>, window <date/time>, limits as in
> docs/e28-gpu-correctness-scope.md §6 with <confirmed values>,
> candidate path <corrected candidate identity/pin>. Scope is
> correctness and host safety only; E29/E30, product kernels,
> models, and speedup claims remain unauthorized.

Until that confirmation exists for a run, the next step is
bringing draft PR #31 into this frame — not another live run.
