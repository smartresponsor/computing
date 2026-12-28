# Computing — bounded M5 closeout and R730 decision plan

2026-12-28 UTC | Evidence baseline 1f37e63a0668e5436a65e095fc999a0fe552601d. Owner requests a finite research plan, consolidation for publication and transition to R730 when ready. Close registered SmolLM2 conversion campaign as a completed experiment with a negative competitive result, not product completion or universal pentary rejection. No additional GPU, runtime, purchase or live authorization follows.

## Decision stages
| Stage | Result | State |
|---|---|---|
| A: math/reference | E28 525 credited GPU compute launches; E29 96 exact launches; bounded protected audits passed | PASS in scope |
| B: Gold performance | Quintrit AVX2 wins 6/8 ternary shapes, GPU wins two batched shapes; no real B1 GPU operator speed win; E30 CPU-first design | Measurement complete, review pending |
| C: model/quality | BitNet actual operator exact; SmolLM2 PTQ/QAT/mixed weights and HellaSwag tested, no equivalent-quality >=5% saving | STOP registered conversion lane; broader E21 partial |
| D: R730 | Actual identity, OS, hardware/NUMA, remote access/health not verified | BLOCKED |
| E: economics | Same-host, same model/quality measure throughput, latency, RSS and energy if metered | Open |
| F: owner decision and release | Adopt/contribute/extend or stop standalone engine; review and publications | Open |

3/6 bounded evidence stages addressed, not 50% product completion. Planning coverage 20/22 (91%) after drafting P19; execution 8/31 touched (26%) after recording E21 evidence; combined 28/53 (53%). No existing completed status, differing effort and optional packages. P20/P21 pending. No broader authorization/dependency relaxation.

## Conclusions
- Retain exact arithmetic semantics, 19-byte base5 encoding of 64 digits, bounded execution and reproducibility, CPU-first design. Numerical correctness does not prove acceleration.
- Adaptive pentary72 vs 48: PPL -4.40% on paired fresh LAMBADA; independent HellaSwag -5.86% correct-ending likelihood PPL, choice accuracy 37→41/128 (uncertain improvement), INT4-72 61/128. Projected tensor bytes -19.07% vs INT4; large model-quality gap. Not actual runtime memory.
- Frozen matrix swaps 0.636% saving near matched INT4 only, no dual gate; 5.085% saving +16.56% PPL. Joint QAT96 at 5.085% improves mixed PPL -2.65% but still +15.77% vs matched INT4. Group-level 5% ranked selection -6.36% PPL vs random equal bytes, +22.54% vs INT4 and +6.66% vs prior joint mixed96; 1% saving near matched only. No practical gate.
- STOP repetitive tiny PTQ/QAT and mixed allocation experiments on Gold, no standalone pentary kernel investment assuming savings/quality. This is not universal inferiority. Native low-bit training would be a distinct hypothesis needing matched controls, data/compute budget, hardware and new holdout; optional later, not critical path.
- Prefer strongest existing OSS CPU baseline. E04 formal decision and release/license review remain separate.

## Finite remaining path (proposed, no new live permission)
1. D/E22 readiness: one read-only session, <=30 minutes. Verify actual R730/R730xd identity/authorized connection, OS/kernel, CPUID/ISA, physical cores/socket/SMT/NUMA, memory population/speed/ECC, disk free/health, cooling and power meters, idle workload/isolation. No disk formatting/RAID/firmware/BIOS/credential change or stress. Current Tailscale peer names do not verify the R730 identity. If missing/unhealthy, stop and record blocker awaiting owner.
2. E22 same-host baseline: one scoped owner GO, prerequisite review; <=2 hours or 48 timed runs, whichever first. Pin existing licensed BitNet b1.58-2B4T I2_S weights/tokenizer and upstream optimized CPU engine. Contexts 128/512, batch 1/4 when supported, 32 deterministic generated tokens, one warm-up + three timed repeats, one socket then both if available. At most two backends (optimized upstream vs qualified candidate only if exact output / integrated admission); 2x2x2x2x3=48 timed runs max. Record TTFT, prefill/decode tokens/s, wall time, peak RSS, CPU/NUMA affinity, clock/thermal/throttle, measured energy per useful token if available. Same weights/input/output length, settings and hardware. Unsupported cases explicit. If no integrated candidate, baseline only and stop, not endless integration. No new model download, GPU, production, synthetic sweep or cluster dispatch. Gold vs R730 is a hardware comparison, not same-host speedup. Partial receipt if time limit reached.
3. E24/P19/E04 scorecard: one <=30 min review. Hard gate: exact same-model contract or independently validated quality (upper paired PPL ratio <=1.05, lower top1 delta >=-1pp; separate task if different weights). At least one meaningful measured improvement: >=1.5x useful throughput without TTFT >10% worse; OR >=30% lower metered joules/useful token at comparable latency; OR >=10% lower peak RSS with speed regression <=10%, same quality. These are proposed thresholds, not measured. Wall energy and RAPL distinct; no energy claim without actual meter. TCO = verified cost of amortized hardware + measured kWh cost + operating/maintenance expense per useful workload; no unmeasured extrapolation. If no practical gate, adopt/contribute or stop custom product lane. E24 full two-server formal scope still pending/owner descoping; E23 R740 optional for interim R730 decision, no R740 extrapolation.
4. F owner review: record E04 adopt/extend/build/stop, missing qualification, license/NOTICE/SBOM and signed evidence; E26 release only after explicit owner review. Publication of preliminary research notes separate from product release. No follow-on without a new hypothesis, fixed compute/time limit and stop criterion.

Owner attention: one scoped GO for each new campaign, not individual run; report milestone result or real blocker. No further Gold experiments while R730 readiness pending.

[Roadmap](roadmap.md), [E30](e30-device-selection-decision.md), [Publication handoff](research-publication-followup-20261228.md), [Evidence index](../qualification/research-publication/evidence-index.json). Raw archive copies on Gold, outside Git, same disk (not offsite backup).
