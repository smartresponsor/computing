# Roadmap and execution gates

Scope reconciliation proposal: M3.G / RUST-24 (#539) is additive to the CPU roadmap. E28 historical experimental evidence (inert sources; DO NOT RUN) is archived at qualification/e28-experimental and its backlog status is in_progress. Existing gates and package authorizations remain unchanged. See [M3.G local GPU qualification](gpu-qualification.md).
Planning baseline v1.0. M0 research, architecture and reuse; M1 oracle and baselines; M2 representation; M3 kernels and execution; M4 adaptive planning; M5 integration/quality; M6 hardware/economics; M7 research release decision. Dependencies, not chronological milestone numbering, govern execution.

G0 reviewed planning and owner GO; G1 licenses/pins/isolated admission; G2 independent baseline and adopt/extend/build/stop; G3 mathematical correctness; G4 qualified ISA and meaningful measured performance; G5 real model quality and economics; G6 owner-approved signed publication with canonical qualification and license/NOTICE/SBOM. If OSS meets goals, adopt/contribute. If no value, stop. E05–E20 may be inapplicable after reuse decision. No product implementation, source dependencies, experiments or runtime change authorized by documentation-only init.

Session protocol: start with selected ID and latest receipt; verify exact source SHA and prerequisites. Small session one packet; medium two adjacent unblocked; larger milestone batch only approved. Stop before exceeding budget, checkpoint scope, hashes, tests/not run, results, blockers and next smallest package. Do not claim completion based on plan. Checkpoint fields: package_id, phase, status, authorization, prerequisite_receipts, scope_completed, files_and_hashes, source_state, commands/tests/not_run, results, blockers, decisions, next_package, updated_at.

## Progress checkpoint — 2026-12-28 UTC

**Latest decision checkpoint:** [M5 registered conversion closeout and finite R730 decision plan](m5-campaign-closeout-r730-decision-plan.md). No further small conversion/QAT experiments on Gold. [Publication handoff for next parts](research-publication-followup-20261228.md). Three of six bounded decision stages addressed; R730 readiness, one bounded same-host workload/economics campaign, then decision/release review remain. No new live authorization.

**Current critical path:** M3.G / E28 all registered Stage 1 cases passed (21/21 guarded GPU compute and 2/2 offline no-launch). Stage 2 registered GPU matrix passed (122/122 distinct cases, 366/366 required successful runs). Standalone metamorphic checks passed (90/90 runs, 18/18 relations across three repetitions); Stage 3 16/16 model-shaped CPU fixtures and 48/48 guarded GPU runs passed; final raw host-safety audit PASS (504/504 native cases); E29 CPU reference 16/16 cases (96 exact calls), Quintrit AVX2 8/8 supported ternary cases (80 exact calls); GPU timing contract, CUDA phase instrumentation, paired execution, cross-language wire codec, held worker/supervisor and synthetic native data plane pass offline; registered E29 GPU timing matrix 16/16 shapes, 48/48 pairs, 96 exact launches completed under consumed grants; protected raw audit 48/48 PASS; E30 decision design recorded (implementation held). The CPU-first research path and conditional build/reuse decision remain in scope.

Counts are *coverage*, not estimated effort or percentage of product completion:
- Planning: 20/22 packages drafted (91%); P19 scorecard drafted, P20/P21 outstanding; formal review not complete.
- Execution: 8/31 packages have recorded work (26%): E01–E04, E21, E28–E30. E21 has bounded model-quality evidence, not full qualification. E01–E03 have demonstrated bounded capabilities; E04 has partial evidence; E28 and E29 have completed bounded qualification; E30 design is recorded; 23 packages are not started in the backlog. There is no completed status in the current schema. Some E05–E20 may be skipped on a reuse decision.
- Combined: 28/53 planning or execution packages touched (53%); this is not product readiness.

| Milestone | Evidence-based status | Next exit criterion |
| --- | --- | --- |
| M0 Research/reuse | Landscape, IP, architecture and candidate comparisons drafted; E04 prototype screen exists | Final adopt/extend/build/stop ADR after comparable measurements and owner/license questions |
| M1 Oracle/baselines | Exact scalar i64 reference; Quintrit AVX2 and BitNet corrected AVX2 paths demonstrated | Review reproducible registered benchmarks; qualify physical CPU baseline |
| M2 Representation | Ternary/pentary packing and immutable prepared weights in prototypes | Canonical versioned format, tails, scale/quantization and sparse layouts |
| M3 CPU execution | Existing CPU kernels, finite groups and projection screen; custom SIMD not justified yet | Decide which native kernels and physical-host tests are needed |
| M3.G GPU | Stage 0 health and direct native Bootstrap GPU path PASS; 23/23 Stage 1 applicable evidence; 145/145 CPU oracle entries; Stage 2 122/122 GPU (366/366 runs), metamorphic 90/90, Stage 3 16/16 (48/48 runs) | Bounded E28 qualification complete; E29 registered timings and protected raw audit complete; E30 design recorded |
| M4 Adaptive | Design drafted; experimental selector only | Measured dense/sparse and CPU/GPU decision policy |
| M5 Product/model | [First real BitNet CPU smoke](m5-bitnet-first-model-smoke.md) PASS twice; model downloaded and whole I2_S uniform-pattern scan passed; [first actual FFN operator](m5-real-operator-parity.md) 41,472/41,472 bit-identical, warm screening favors reference; [actual autoregressive B=1](m5-real-operator-b1.md) 6,912/6,912 exact, same-core reference faster; [real B1 GPU pilot](m5-real-operator-gpu-pilot.md) 3/3 pairs, 6 exact launches, GPU warm integer API slower than CPU full operator; [matched alphabet quality screen](m5-alphabet-quality-screen.md) completed: pentary improves on ternary, both naive PTQ arms fail quality; [activation-aware calibration](m5-calibration-quality-screen.md) 7/7 arms, pentary top-1 20.15% vs INT4 36.52%, original 38.82%; no equal-quality win; [fixed-code scale distillation](m5-scale-distillation-screen.md) complete (3/3 training, 7/7 evaluation), ternary 7.65%, pentary 21.32%, best INT4 37.84%, original 40.29% on fresh windows; [code-changing QAT V1](../qualification/m5-code-qat/V1_BLOCKED.md) resource stop, V2 recomputed STE offline qualified but full-model MCP timeout, V3 checkpointed segments prepared; [V3 code QAT](m5-code-qat-screen.md) completed 18/18 segments, 10/10 fresh TinyStories arms; pentary 30.74%, INT4 47.84%, original 50.00%; [mixed precision block screen](m5-mixed-precision-screen.md) 30/30 ablations, 9/9 evaluations, sensitivity ranking improves equal-storage controls, no near-INT4 candidate | Decision-focused real workload with demonstrated gap, conditional graph substitution, quality/economics; whole model unchanged |
| M6 Hardware/economics | Local GTX 1650 verified on short tests, server plan drafted | Native R730xd/R740xd measurement, equivalent-quality value proof |
| M7 Release | Not started | License, canon, owner decision; research release only if justified |

Immediate sequence:
1. Reconcile and review the two draft GPU PRs against current master (`8fa5b455f13fb40852f86e505afbcced3726e6cc`; PR #31 archival evidence merged). PR #32 loader and PR #33 supervisor remain open; retain the exact executed SHAs and receipts.
2. E28: 23/23 registered Stage 1 entries have applicable evidence (21/21 guarded GPU compute, 2/2 offline no-launch). Stage 2 worker/supervisor 122/122 offline binding and CPU oracle PASS. All registered Stage 2 shapes and three repeats each passed exact independent CPU oracle comparison: 122/122 distinct, 366/366 runs. Consolidated receipt records 357,984 exact numerical output bytes, 16,288 sensor samples and 1,098 role cleanup observations. Standalone metamorphic checks passed: 30/30 distinct, 90/90 GPU runs and 54/54 actual-output relation-repeat assertions; Stage 3 16/16 model-shaped fixtures and 48/48 GPU runs passed, with 3,133,440 exact numerical bytes. All registered numerical cases complete; protected host-safety audit 504/504 PASS for credited windows, see [E28 receipt](e28-gpu-correctness-receipt.md). Maintain exact ternary/pentary GEMV/GEMM, signed extrema, overflow/bounds, explicit unsupported/invalid/zero handling, raw telemetry, output and cleanup evidence. Stop on first fault, no automatic retry; every new live campaign requires bounded owner grant.
3. E29: CPU packed-oracle reference measured, 16/16 and 96 exact calls; [paired timing plan and receipt](e29-paired-performance.md). Quintrit AVX2 comparator 8/8, 80 exact calls; pure bounded pair receipt contract passes offline. CUDA driver phase instrumentation passes offline (20 default/22 feature tests). Paired execution and wire codec pass offline (16/16 wire shapes, 2,088,960 reference bytes). Held native worker/supervisor and generated native data plane PASS offline; all 16/16 shapes, 48/48 paired repeats, 96 exact GPU launches and 2,800 sensor samples PASS. Three-repeat medians are exploratory; optimized CPU comparison and raw audit remain separate from production qualification. Protected raw audit 48/48 PASS; E30 design recorded.
4. E30: [device selection design](e30-device-selection-decision.md) recorded; CPU-first, no automatic dispatch, no measured long-horizon crossover. E04 reuse/owner review remains.
5. Owner direction: first real model BitNet b1.58 2B4T obtained and CPU smoke passed twice; next preregister same-model workload and comparable OSS reference; no further synthetic campaigns without specific need. Real B1 GPU pilot 3/3 paired cases passed exact client parity; no performance advantage on Gold, so keep CPU-first and do not expand this GPU workload. Matched SmolLM2-135M three-arm quality screen complete: naive group64 ternary/pentary top-1 0.15%/2.79% versus 40.17% reference; activation-aware calibration with separate train and fresh validation PASS as a completed experiment (seven arms): pentary 20.15% top-1, INT4 36.52%, original 38.82%; fixed-code scale-only distillation completed with 16 steps/1,024 train tokens each and fresh final windows; PPL improves for ternary/pentary but INT4 degrades under the same schedule. Code-changing rank8 QAT preregistered with fresh TinyStories benchmark; first V1 attempt stopped at 4,758,724 KiB RSS above 3,600,000 cap, no training completion or evaluation. V2 recomputed layer backward exact forward/gradient fixtures PASS, synthetic saved storage reduced 95.88%; V2 owner-approved training call timed out at transport, no completed output or metrics. V3 owner-approved four-step checkpoint/resume completed 18/18 segments (72 steps, 3 variants), peak RSS 1,702,844 KiB under original 3,600,000 cap. Fresh TinyStories evaluation 10/10: ternary 15.29%, pentary 30.74%, INT4 47.84%, reference 50.00%. All improve vs calibrated initial, no equivalent-quality win. Mixed pentary/INT4 block sensitivity completed with fresh LAMBADA benchmark: ranked15 beats uniform15 PPL by 13.82% at same storage, but no mixed arm meets near-INT4 quality. Next consider finer allocation and compact scale metadata versus strong practical INT4 baseline, or stop this lane. No native performance claims. Physical server CPU qualification can proceed when ready; model quality, economics and release remain unqualified.

Registered Stage 1+2 applicable distinct evidence: 145/145 (100%); Stage 2 repeat depth 366/366. The separate metamorphic cohort and Stage 3 are also complete. Final protected raw host-safety audit passed for all credited scopes; bounded E28 qualification complete with historical failed scopes and unavailable independent idle-journal export disclosed. Direct execution infrastructure is qualified for bounded owner-approved campaigns, not production. All registered matrix and Stage 3 grants are consumed.

No new live authorization, master mutation or production activation follows from this progress checkpoint. [Consolidated Stage 2 matrix receipt](../qualification/e28-external-supervisor/fixtures/e28-stage2-matrix-receipt.json). [Exact Stage 1 receipt](../qualification/e28-external-supervisor/README.md#stage-1--all-21-gpu-compute-cases-and-two-offline-no-launch-contracts-pass-2026-12-27-utc).

## P00 — Freeze planning snapshot (M0, RUST-1)
- Dependencies: none
- Scope: Define scope, owner, objectives, prohibitions, HOLD status, source index and task map.
- Deliverable: Charter + decision log
- Acceptance: Every objective has measurable criteria; no code changes.
- Authorization: planning_only

## P01 — Source audit & provenance (M0, RUST-2)
- Dependencies: P00
- Scope: Record source hashes, distinguish public facts, hypotheses and rights, reconstruct metrics without copying code.
- Deliverable: Source dossier + claim register
- Acceptance: Reproducible references; GOPS unverified; license not OSS.
- Authorization: planning_only

## P02 — Competitive inventory (M0, RUST-3)
- Dependencies: P00
- Scope: Evaluate BitNet, T-MAC, llama.cpp, oneDNN, Quintrit, Candle, tract, mistral.rs and BitNet-rs at pinned commits: API, ISA, features, maturity, limitations and activity.
- Deliverable: Comparison matrix
- Acceptance: Each candidate has a pin, license, supported ISA, evidence and gaps; unknowns explicit.
- Authorization: planning_only

## P03 — IP & supply-chain admission (M0, RUST-4)
- Dependencies: P01, P02
- Scope: Review SPDX, NOTICE, transitive dependencies, model licenses and provenance; identify patent/commercialization questions for legal review.
- Deliverable: IP register + dependency allowlist
- Acceptance: No proprietary source reuse; unverified materials excluded.
- Authorization: planning_only

## P04 — Product boundary specification (M0, RUST-12)
- Dependencies: P00
- Scope: Specify consumers, library, non-goals, inputs/outputs, ownership, dependency boundaries, errors and lifecycle.
- Deliverable: PRD + system context + boundary matrix
- Acceptance: Every component has responsibility, contract and forbidden dependencies.
- Authorization: planning_only

## P05 — Architecture governance crosswalk (M0, RUST-13)
- Dependencies: P04
- Scope: Map Canon001/004/006/019, PAQ-12, Gating and Inspecting; define native checks and future profile fixtures.
- Deliverable: Canon crosswalk + proposal
- Acceptance: No new IDs or PASS claims; paired PAQ prerequisite explicit.
- Authorization: planning_only

## P06 — Rust design conventions (M0, RUST-14)
- Dependencies: P04, P05
- Scope: Define role-first modules, dependency DAG, visibility, traits, errors, unsafe policy, tooling and single-crate versus workspace ADR.
- Deliverable: Architecture spec + ADRs
- Acceptance: No Ports and Adapters or /src/Domain/; no scaffold; proposed until canon approved.
- Authorization: planning_only

## P07 — Preliminary build/reuse decision (M0, RUST-4)
- Dependencies: P02, P03, P04, P06
- Scope: Shortlist adopt, extend, build or stop; weight criteria; defer decision until comparisons.
- Deliverable: ADR-001 provisional
- Acceptance: No product scope freeze or code; IP and correctness hard gates.
- Authorization: planning_only

## P08 — Numerical API contract (M1, RUST-15)
- Dependencies: P04
- Scope: Specify shapes, strides, dtype, group scales, accumulation, zero-length policy, bounds, aliasing, Result, memory limits and output validity.
- Deliverable: Interface and numerical specification
- Acceptance: Negative cases and checked size/overflow proofs included.
- Authorization: planning_only

## P09 — Benchmark protocol pre-registration (M1, RUST-22)
- Dependencies: P08, P02
- Scope: Freeze synthetic/real fixtures, baselines, topology, affinity, repeats, warm/cold, density axes, statistics and exact versus quality comparisons.
- Deliverable: Benchmark protocol + evidence schema
- Acceptance: Different workloads explicitly identified; metric denominators distinct.
- Authorization: planning_only

## P10 — Scalar oracle & reference harness design (M1, RUST-5)
- Dependencies: P08, P09
- Scope: Design independent Python/NumPy and Rust i64 verification, golden vectors, exhaustive small matrices, edge cases, benchmark wrapper and failure criteria.
- Deliverable: Test design + oracle spec
- Acceptance: Unknown does not equal PASS; plan only.
- Authorization: planning_only

## P11 — Lab and host plan (M6, RUST-10)
- Dependencies: P09
- Scope: Plan inventory: R730xd E5-2680 v4, R740xd Gold 6130, actual CPUID, memory channels, power/thermal and isolated lab.
- Deliverable: Hardware qualification procedure
- Acceptance: AVX2 versus AVX512F/BW; no VNNI/VBMI/AMX assumption; availability unverified.
- Authorization: planning_only

## P12 — Quantization specification (M2, RUST-16)
- Dependencies: P08
- Scope: Define ternary/pentary alphabets, rounding ties, scales/groups, calibration, clipping and accuracy; defer four-level until justified.
- Deliverable: Math spec + vector catalogue
- Acceptance: Lossless packing separated from lossy quantization; no unknown scale defaults.
- Authorization: planning_only

## P13 — Representation specification (M2, RUST-17)
- Dependencies: P12
- Scope: Compare dense trits/base5, bitplanes, bitmap plus codes and block-sparse; specify tails, canonical encoding, invalid bytes, alignment, metadata and limits.
- Deliverable: Format spec + memory formulas
- Acceptance: All 125 base5 tuples, reject 125..255 if canonical triplet; partial block policy documented.
- Authorization: planning_only

## P14 — Kernel architecture design (M3, RUST-18)
- Dependencies: P08, P13
- Scope: Design scalar then SIMD, tiling, GEMV/GEMM distinction, safe CPU dispatch wrappers, ISA contract and unsafe boundaries.
- Deliverable: Kernel and dispatch spec
- Acceptance: No unsupported instruction path; hot loop allocation/IO prohibited.
- Authorization: planning_only

## P15 — Executor design (M3, RUST-19)
- Dependencies: P14
- Scope: Immutable prepared W, exclusive scratch, disjoint outputs, resource budget, cancellation safe points, pooling/NUMA decision.
- Deliverable: Lifecycle + concurrency spec
- Acceptance: No global mutable state; no nested oversubscription; deterministic exact outputs.
- Authorization: planning_only

## P16 — Planner and adaptive policy design (M4, RUST-20)
- Dependencies: P13, P14, P15
- Scope: Specify selection inputs, cost components, static baseline, tuning holdout, fallback, cache invalidation; distinguish W vs X sparsity.
- Deliverable: Planner spec + decision table
- Acceptance: No adaptive selection without measured break-even; include conversions.
- Authorization: planning_only

## P17 — Integration boundary design (M5, RUST-21)
- Dependencies: P08, P15, P02
- Scope: Choose candidate framework custom op, CLI thin shell, format loader, optional Python, explicit deferred FFI, no graph/runtime rewrite.
- Deliverable: Integration spec + compatibility matrix
- Acceptance: Library independent from shell; weights and framework license distinct.
- Authorization: planning_only

## P18 — Real-model validation design (M5, RUST-9)
- Dependencies: P09, P17
- Scope: Pre-register same-model parity, calibrated alternate model quality, prompt/context, retrieval, perplexity, token/energy, dataset and licenses.
- Deliverable: Model acceptance protocol
- Acceptance: No comparison of incompatible quantizations as exact parity; target thresholds before experiments.
- Authorization: planning_only

## P19 — Economic validation design (M6, RUST-23)
- Dependencies: P09, P11, P18
- Scope: Define TCO formula and measured denominator, memory/energy benefits, confidence, acceptance waves and stop criteria.
- Deliverable: Acceptance scorecard
- Acceptance: At least one useful measured advantage and quality gate; no marketing claim from synthetic only.
- Authorization: planning_only

## P20 — Release and ownership design (M7, RUST-11)
- Dependencies: P03, P05, P07, P19
- Scope: Prepare research repository admission, versioning, licensing, signing, verification, experimental status and rollback. Documentation-only naming is separately authorized.
- Deliverable: Release plan + naming shortlist
- Acceptance: No product release/code or production mutations.
- Authorization: planning_only

## P21 — Planning review and owner checkpoint (M0, RUST-1)
- Dependencies: P07, P10, P11, P12, P13, P14, P15, P16, P17, P18, P19, P20
- Scope: Review traceability, ADR queue, blockers, package fit and budget; obtain explicit authorization for selected execution batch.
- Deliverable: Planning readiness receipt
- Acceptance: All docs reviewed; unresolved decisions explicit; HOLD persists until owner GO.
- Authorization: planning_only

## E00 — Admission & isolated research workspace (M0, RUST-4)
- Dependencies: P21
- Scope: After explicit GO: select scope and approved isolated checkout/toolchain; verify source pins, dependencies, licenses and execution permissions.
- Deliverable: Admission receipt
- Acceptance: Documentation-only repository permitted; no product implementation before reuse gate; stop on permission/licensing uncertainty.
- Authorization: HOLD_OWNER_GO

## E01 — Independent reference harness (M1, RUST-5)
- Dependencies: E00
- Scope: Write minimal oracle, deterministic fixtures, exact contract tests and machine-readable output in isolated research scope.
- Deliverable: Oracle + tests + receipts
- Acceptance: Golden/negative/overflow vectors pass; no SIMD before oracle.
- Authorization: HOLD_OWNER_GO

## E02 — Qualify strongest existing Rust candidates (M1, RUST-3)
- Dependencies: E01
- Scope: Run selected compatible Rust upstreams, verify output, capture ISA and raw metrics; one candidate per session if needed.
- Deliverable: Per-upstream receipts
- Acceptance: Same inputs and precision; incompatible cases explicitly separated.
- Authorization: HOLD_OWNER_GO

## E03 — Qualify strongest non-Rust baselines (M1, RUST-5)
- Dependencies: E01
- Scope: Run BitNet/T-MAC/llama.cpp and appropriate INT8 baseline where comparable.
- Deliverable: Baseline receipts
- Acceptance: Pinned versions, matching workload, actual CPU fields and statistical output.
- Authorization: HOLD_OWNER_GO

## E04 — Final build/reuse go/no-go (M0, RUST-4)
- Dependencies: E02, E03
- Scope: Decide adopt/contribute/extend/build/stop; freeze product scope only with owner approval; require measurable gap or credible testable hypothesis. Computing is the research repository name.
- Deliverable: Final ADR + owner decision
- Acceptance: If no gap, avoid standalone product; implementation branch blocked unless authorized.
- Authorization: HOLD_OWNER_GO

## E05 — Scalar quantization and exact semantics (M2, RUST-16)
- Dependencies: E04
- Scope: Implement admitted quantization formats only; start ternary/pentary if justified, i64 bounds, independent oracle.
- Deliverable: Math tests and documented APIs
- Acceptance: Exact discrete parity; float error metric preregistered.
- Authorization: HOLD_OWNER_GO

## E06 — Dense codecs and prepared weights (M2, RUST-17)
- Dependencies: E05
- Scope: Implement selected lossless dense encoding, tail and metadata validation; property/fuzz test.
- Deliverable: Codec tests + memory receipts
- Acceptance: Exhaustive roundtrip, malformed rejection, included overhead.
- Authorization: HOLD_OWNER_GO

## E07 — Sparse layout prototype (M2, RUST-17)
- Dependencies: E06
- Scope: Implement independent bitmap/block candidate only where gap confirmed; measure size/density and decode cost.
- Deliverable: Sparse codec receipts
- Acceptance: Exact parity, malformed masks, density break-even measured.
- Authorization: HOLD_OWNER_GO

## E08 — Portable scalar GEMV (M3, RUST-18)
- Dependencies: E06
- Scope: Validated GEMV B=1 with exact oracle, no allocation in inner loop.
- Deliverable: Scalar GEMV + bench
- Acceptance: Random/edge/tail/stride cases pass.
- Authorization: HOLD_OWNER_GO

## E09 — Portable scalar GEMM (M3, RUST-18)
- Dependencies: E08
- Scope: Validate batch >1 and distinct outputs; blocking experiments outside oracle.
- Deliverable: Scalar GEMM + bench
- Acceptance: Exact equality with independent oracle.
- Authorization: HOLD_OWNER_GO

## E10 — ISA dispatch and safety envelope (M3, RUST-18)
- Dependencies: E09
- Scope: Runtime CPUID+OS state, safe entry points, unsupported ISA negative tests.
- Deliverable: Dispatch receipt + unsafe inventory
- Acceptance: Scalar fallback on all targets; no unconditional AVX.
- Authorization: HOLD_OWNER_GO

## E11 — AVX2 GEMV (M3, RUST-18)
- Dependencies: E10
- Scope: Prototype small variants LUT/bitplane etc, test exactness then benchmark.
- Deliverable: AVX2 GEMV results
- Acceptance: Correct fallback, tail/overflow and measured comparison.
- Authorization: HOLD_OWNER_GO

## E12 — AVX2 GEMM (M3, RUST-18)
- Dependencies: E11
- Scope: Tile/block batch and weight reuse; compare variants with held-out sizes.
- Deliverable: AVX2 GEMM results
- Acceptance: Exact and measured against strongest comparable baseline.
- Authorization: HOLD_OWNER_GO

## E13 — AVX512F/BW GEMV (M3, RUST-18)
- Dependencies: E10
- Scope: Qualify exact ISA and freq effect on available Gold 6130 class hardware.
- Deliverable: AVX512 GEMV receipt
- Acceptance: No VNNI/VBMI assumption; compare AVX2 same host.
- Authorization: HOLD_OWNER_GO

## E14 — AVX512F/BW GEMM (M3, RUST-18)
- Dependencies: E13
- Scope: Separate batch prefill kernels; vary tile and frequency.
- Deliverable: AVX512 GEMM receipt
- Acceptance: Exact and repeatable; if hardware unavailable, BLOCKED.
- Authorization: HOLD_OWNER_GO

## E15 — Session, scratch and error handling (M3, RUST-19)
- Dependencies: E09, E10
- Scope: Implement validated preparation/session/lifetime, bounded scratch, cancellation and invalid output semantics.
- Deliverable: Lifecycle tests
- Acceptance: Input immutable, scratch exclusive, no hidden allocations warmed.
- Authorization: HOLD_OWNER_GO

## E16 — Multicore and NUMA (M3, RUST-19)
- Dependencies: E15
- Scope: Bound thread policy, work partition, affinity/NUMA experiments; compare single/multi without oversubscription.
- Deliverable: Scaling curves + concurrency tests
- Acceptance: Determinism exact, thread caps, no races.
- Authorization: HOLD_OWNER_GO

## E17 — Sparse kernel and density crossover (M4, RUST-20)
- Dependencies: E07, E11, E15
- Scope: Implement one measured sparse kernel; sweep W and X separately + structured patterns.
- Deliverable: Sparse comparison evidence
- Acceptance: Measured break-even with exact output; no gain means remove/disable.
- Authorization: HOLD_OWNER_GO

## E18 — Adaptive planner and fallback (M4, RUST-20)
- Dependencies: E17, E12, E16
- Scope: Implement deterministic decision table, memory limits and holdout tuning; use only qualified ISA paths.
- Deliverable: Planner + regression receipts
- Acceptance: Beats static or justified; fallback reproducible; no hidden repacking.
- Authorization: HOLD_OWNER_GO

## E19 — Minimal CLI and evidence shell (M5, RUST-21)
- Dependencies: E15, E18
- Scope: Thin file input/validation, capability report, run, bench/verify; versioned JSON, exit codes.
- Deliverable: CLI acceptance
- Acceptance: No I/O inside core; malformed input fail closed.
- Authorization: HOLD_OWNER_GO

## E20 — Upstream custom operator (M5, RUST-21)
- Dependencies: E19
- Scope: Integrate minimal chosen framework without duplicated graph/tokenizer; license and version pinned.
- Deliverable: Integration tests
- Acceptance: Same model exact/tolerance contract, rollback to upstream.
- Authorization: HOLD_OWNER_GO

## E21 — Document science & model quality (M5, RUST-9)
- Dependencies: E20
- Scope: Run embedding/retrieval and low-bit LLM test sets, separate prefill/decode, same quality threshold.
- Deliverable: Model quality receipts
- Acceptance: Quality threshold preregistered; no synthetic-only claim.
- Authorization: HOLD_OWNER_GO

## E22 — R730xd native qualification (M6, RUST-10)
- Dependencies: E12, E16, E18
- Scope: Actual machine, physical cores/SMT/NUMA, clock/thermal, wall/RAPL as available.
- Deliverable: R730xd report
- Acceptance: Actual configuration recorded; missing host = BLOCKED.
- Authorization: HOLD_OWNER_GO

## E23 — R740xd native qualification (M6, RUST-10)
- Dependencies: E14, E16, E18
- Scope: Actual Gold 6130 system, AVX2 vs AVX512 BW, socket scaling and frequency.
- Deliverable: R740xd report
- Acceptance: No unmeasured extrapolation; missing host = BLOCKED.
- Authorization: HOLD_OWNER_GO

## E24 — Economic and product acceptance (M6, RUST-23)
- Dependencies: E21, E22, E23
- Scope: Evaluate worthwhile gap at equal quality and comparable workload, include memory, energy, maintenance, throughput.
- Deliverable: Go/no-go scorecard
- Acceptance: Target ≥1.5x or measured meaningful alternative; 30% energy stretch target; no result fabrication.
- Authorization: HOLD_OWNER_GO

## E25 — Canonical Rust profile qualification (M7, RUST-13)
- Dependencies: E04
- Scope: Only after PAQ paired baseline: approved common rule mapping/native checks; positive/negative fixtures and reviewed governance changes.
- Deliverable: Paired profile receipts
- Acceptance: No duplicate Canon IDs or unqualified PASS; independent of research.
- Authorization: HOLD_OWNER_GO

## E26 — Research release decision (M7, RUST-11)
- Dependencies: E24, E25
- Scope: If owner approves, signed reviewed publication of qualified scope; docs/NOTICE/SBOM/changelog/limitations.
- Deliverable: Versioned research release receipt
- Acceptance: No production activation, Release Broker or runtime change.
- Authorization: HOLD_OWNER_GO

## E27 — Post-release debt and optional roadmap (M7, RUST-11)
- Dependencies: E26
- Scope: Record regressions, unsupported targets, next ISA, models, commercialization and extension options.
- Deliverable: Debt register + next decision
- Acceptance: No auto-expansion; owner approves follow-on.
- Authorization: HOLD_OWNER_GO

## E28 — Local CUDA correctness qualification (M3.G, RUST-24)
- Progress (2026-12-27 UTC): 21 guarded ternary/pentary CUDA cases passed, two no-launch offline; 145/145 CPU fixtures match; Stage 2 registered matrix 122/122 distinct and 366/366 runs PASS; standalone metamorphic checks 90/90 runs and 18/18 relations PASS; Stage 3 16/16 and 48/48 runs PASS; final native raw audit 504/504 PASS, bounded qualification complete. [Evidence](../qualification/e28-external-supervisor/README.md#stage-1--all-21-gpu-compute-cases-and-two-offline-no-launch-contracts-pass-2026-12-27-utc).
- Dependencies: E01
- Scope: Bounded opt-in local GTX 1650 CUDA experiment using admitted existing interfaces; exact ternary/pentary GEMV/GEMM vs independent i64 oracle; no new dependencies or production runtime.
- Deliverable: Raw correctness and host-safety receipt
- Acceptance: Exact results, checked bounds and tails; declared resource caps and no host error or thermal stop; unavailable capabilities reported honestly.
- Evidence: qualification/e28-experimental archives historical unpacked and packed sm_75 PTX, inert Python source (DO NOT RUN), and sanitized manifests on baseline cdd7fb5a8223c2ede949ac7325eb6554998e8b5d. CPU oracle sources match 28b1fd9e7b74579038af2fa2d5025217b63feaae. The packed backend is not production-ready. The historical JIT size ABI defect requires host-safety requalification. The corrected Python candidate is offline review only. The Rust Driver API loader is in PR #32; the guarded inline and full-output workers passed all 21 Stage 1 GPU compute cases across bounded supervised windows; All registered E28 numerical matrix and repeat cases passed; final native raw audit 504/504 PASS; bounded E28 qualification complete.
- Authorization: OWNER_GO_E28_CONFIRMED_2026-12-26_EXPERIMENTAL_ONLY (OD-2026-12-26-E28); Stage 1, Stage 2 and Stage 3 campaign scopes consumed; further live run requires a new owner-named bounded campaign.

## E29 — Paired CPU/GPU projection and weight reuse screen (M3.G, RUST-24)
- Dependencies: E28
- Scope: Replay identical existing synthetic CPU projection fixtures; measure prepared-device-weight reuse, H2D/D2H, synchronization, allocation and total latency.
- Progress (2026-12-28 UTC): CPU reference 16/16, Quintrit AVX2 8/8 supported, GPU 16/16 shapes ×3 pairs PASS, 96 actual launches; [matrix timing receipt](../qualification/e28-external-supervisor/fixtures/e29-matrix-timing-receipt.json); protected bulk raw audit 48/48 PASS; exact receipt in E29 document.
- Deliverable: Paired raw timing, correctness and resource receipt
- Acceptance: Same input hashes and exact discrete outputs; cold/warm and transfer-inclusive costs reported; no speedup claim based solely on kernel time.
- Authorization: consumed E29 owner pilot and matrix grants; no further GPU runs authorized.

## E30 — Adaptive CPU/GPU decision design (M3.G, RUST-24)
- Dependencies: E29
- Scope: Design crossover policy, explicit device selector, capability and resource gates and CPU fallback; implementation only after separate review.
- Deliverable: [Decision receipt and proposed planner contract](e30-device-selection-decision.md). Design recorded; owner review pending.
- Acceptance: Measured evidence supports adopt/extend/stop, stable mathematical contracts, no automatic production dispatch or network execution.
- Authorization: owner-approved sequence/design only; implementation, live execution and production HOLD_OWNER_GO.
