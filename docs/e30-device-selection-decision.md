# E30 — Device selection decision and model-first exit

Status: evidence-backed **design proposal**, not execution policy or production admission.
Owner direction 2026-12-28 UTC: finish E30, then move directly to one real model;
do not add synthetic campaigns merely for more coverage. E29 registered
48/48 pairs and protected raw audit passed. All live grants consumed.
Evidence: [E29](e29-paired-performance.md),
[raw audit](../qualification/e28-external-supervisor/fixtures/e29-protected-raw-audit.json),
exact audited E29 index SHA256 fcc305c56618b02781604fb0405fbc1617feab3988119c3dbf03b24e32fd8fba.
Audit SHA256 358dd465bcccf5f4278c16822580d2be3954f3d3216842503b0b4281b397fda3.
No runtime or new GPU work.

## Decision

Retain **CPU-first** for local research, explicit GPU-only experiments on
verified admissible shapes. The optimized warm ternary CPU comparator wins
six of eight observed shapes (two near ties). GPU warm API wins two batched
shapes, not one-shot end-to-end. Pentary lacks a comparable optimized CPU
backend. The scalar CPU reference remains a correctness oracle, not the
performance target. BitNet corrected retained-weight CPU comparator on Gold
remains missing; the cloud VM ordering cannot fill that hole. No new custom
SIMD, GPU kernel, permanent dispatch or product scope is justified yet.

| Ternary M×K, B | CPU warm ms | GPU warm API ms | Observed median winner |
|---|---:|---:|---|
| 1024×1024, 1 | 0.122 | 0.289 | CPU |
| 1024×1024, 4 | 0.468 | 0.367 | GPU API only |
| 2560×2560, 1 | 0.604 | 0.629 | near tie |
| 2560×2560, 4 | 2.551 | 2.568 | near tie |
| 6912×2560, 1 | 1.510 | 3.958 | CPU |
| 6912×2560, 4 | 6.652 | 9.685 | CPU |
| 2560×6912, 1 | 1.717 | 2.349 | CPU |
| 2560×6912, 4 | 6.254 | 5.206 | GPU API only |

Illustrative crossover sensitivity only: for N>=2, assume
Tgpu(N)=measured pair wall+(N-2)×warm API median, and
Tcpu(N)=CPU cold median+(N-1)×CPU warm median. For the two GPU-faster
warm cells the median arithmetic yields 6,947 and 853 calls respectively,
with illustrative GPU session times 3.263 and 5.507 s. These are **not
measured break-evens**: GPU pair wall includes setup/cleanup, CPU values
are API-level, reuse beyond two launches has not been demonstrated,
the statistics are only 3 GPU and 5 CPU pairs, and one hypothetical
session exceeds the current five-second pair cap. Never turn these
numbers into an admission threshold. For the six cells without positive
warm advantage this simplistic equation has no sustained GPU crossover
in the observed cost model. No rate, energy or model-quality claim.

## Proposed planner contract, no implementation

Keep P08/P14–P16 mathematical and resource contracts authoritative.
Selection is pure and cannot confer device access, start a worker or
extend a grant. Existing research Auto behavior is unchanged.

- Intent: explicit CPU, explicit GPU, or automatic (future).
- Inputs: exact backend and pinned host/device fingerprint, alphabet,
  format version, scale/shape, immutable weight identity, declared
  finite reuse horizon, actual memory/threads/process budgets,
  execution permission and comparable cost-record identity.
- CPU default: exact supported CPU implementation; validate ISA and
  shape, reject unsafe narrow paths; reference oracle remains correct
  but not a speed benchmark. No automatic GPU selection from E29.
- Explicit GPU: only eligible, already-qualified identity/fixture
  and an independently admitted bounded window with compatible
  representation/size, thermal/power/telemetry and containment gates.
  Explicit GPU request with missing authorization, incompatible
  shape, unsupported capability or invalid input fails before dispatch.
- Future automatic GPU: require representative matched end-to-end
  measurements and a validated reuse horizon with a positive cost
  margin exceeding measured noise. Missing/stale evidence, unequal
  semantics, out-of-range horizon, unmatched hardware, unsupported
  pentary comparator or missing resource facts cannot justify GPU.
- CPU fallback only before dispatch for a specifically allowed
  backend-unavailable condition and an explicit consumer fallback
  policy. Never mask input/overflow, contract, device, telemetry,
  corruption, timeout, partial-output, cleanup or safety faults.
  Preserve non-retry, no partial result and no silent reroute.
- Evidence/result: typed selection or rejection, reason codes,
  matched cost-record ID, exact requested/effective backend,
  declared resource/reuse scope; selection is not a grant.

Acceptance fixtures for later implementation (offline, no new
synthetic GPU campaign): unknown host or evidence => no Auto GPU;
unsupported alphabet/format/ISA => explicit rejection; no owner
grant => explicit GPU rejection; stale evidence or changed weights
=> no GPU plan; only allowed pre-start BackendUnavailable can fall
back when the caller requested it; started backend fault, wrong
result, thermal stop or cleanup failure => fail closed, never retry;
valid CPU explicit/default remains CPU and exact; model workloads
without matching records cannot masquerade as registered fixtures.

## E04 decision recommendation and next real-model exit

Recommend adopt existing qualified CPU paths behind the contract,
retain the GPU lane as bounded research, and defer standalone kernel
investment until measured user value. The E04 final adoption/license
decision still requires the owner review; neither E30 nor the raw
audit qualifies a release.

Next: select **one small licensed model** with a comparable
existing implementation and compatible ternary/quantized semantics.
Freeze model weights, tokenizer, versions, prompts/context/batches,
precision, sampling and reference metrics; measure exact operator
parity where possible and equivalent-quality model results where
exact parity is inapplicable. Start with a CPU-only reference and
integrate only the needed operator; compare optimized CPU and
qualified local GPU/adaptive lanes only when meaningfully
compatible and separately authorized. Record TTFT, prefill/decode
tokens/s, total wall time, peak RAM/VRAM, and measured energy per
useful output; no energy inference from instantaneous power.
Report unsupported cases and no invented quality/efficiency gains.
Run a comparable strongest OSS baseline (including corrected
BitNet if compatible). Repeat on verified R730xd when available;
server setup can proceed independently. Select license/weights
and device fit **before** fetching anything. Model acquisition,
execution and integration are separate scoped decisions; no
production, network or cluster dispatch is authorized here.
