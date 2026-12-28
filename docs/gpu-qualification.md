# M3.G — Local GPU qualification and adaptive execution


On 2026-12-27 UTC, 21 distinct owner-authorized guarded CUDA cases passed on GTX 1650 Max-Q, including ternary/pentary GEMV, batch, negative extremum and tail. Exact independent i64 output, GUARDS 1, verified cleanup and idle return. See [Stage 1 exact receipts](../qualification/e28-external-supervisor/README.md#stage-1--all-21-gpu-compute-cases-and-two-offline-no-launch-contracts-pass-2026-12-27-utc). CPU oracle matrix 145/145; Stage 1 GPU compute 21/21 (13 inline, 8 full), plus 2/2 no-launch cases offline, Stage 2 registered matrix 122/122 distinct cases and 366/366 successful repeats; [consolidated receipt](../qualification/e28-external-supervisor/fixtures/e28-stage2-matrix-receipt.json). Standalone metamorphic checks passed (90/90 GPU runs, 18/18 relations over three repeats; [receipt](../qualification/e28-external-supervisor/fixtures/e28-metamorphic-receipt.json)). Stage 3 registered model-shaped matrix passed 16/16 distinct and 48/48 runs ([receipt](../qualification/e28-external-supervisor/fixtures/e28-stage3-receipt.json)). E28 bounded registered qualification PASS; protected raw audit 504/504 native cases verified ([receipt](e28-gpu-correctness-receipt.md)); historical Python archive remains inert and unqualified. No performance or production qualification claim. `LIVE_SUPERVISION_ENABLED=false` and `PRODUCTION_READY=false`; one-time authorizations consumed. E29/E30 remain HOLD.

Status: E28 historical experimental evidence is archived (DO NOT RUN). Backlog status is in_progress; bounded qualification recorded; E29 requires separate owner authorization. RUST-24 / Vikunja #539.
Baseline: master cdd7fb5a8223c2ede949ac7325eb6554998e8b5d (PR #30). CPU oracle sources match 28b1fd9e7b74579038af2fa2d5025217b63feaae.
E28 artifacts: qualification/e28-experimental. Authorization: bounded E28 experiment only, per OD-2026-12-26-E28 and docs/e28-gpu-correctness-scope.md; historical runs are an authorized experiment/observation, not a qualification. The packed backend is not production-ready. E29 and E30 remain not started. Existing bounded owner GO exceptions and the global HOLD default are unchanged. No new production dependencies and no CPU behavior change.

## Available evidence (owner SSH, 2026-12-25)

- HP Spectre x360 Ubuntu: NVIDIA GeForce GTX 1650 Mobile, 4096 MiB VRAM, PCI bus 0000:01:00.0; NVIDIA-SMI/KMD 620.73.04, reported CUDA UMD 13.5. One successful restart and SSH recovery reported.
- NVML snapshot: 56 C, 11 W / 35 W, 6 MiB occupied, 0% utilization; Xorg held 4 MiB. Not a sustained thermal or power characterization.
- CUDA smoke test returned sentinel 42; transfer integrity PASS. Reported H2D 6.13 GB/s, D2D 47.84 GB/s, D2H 6.24 GB/s. No raw repeat data or full workload receipt: not a decision-grade benchmark.
- CPU lab: owner reports R730xd with 192 GB RAM and two CPUs. Confirm exact CPU, NUMA, memory, kernel and measured baseline before comparative lab claims.
- Prior freeze/power/thermal history is unresolved for sustained compute. One successful reboot and smoke tests do not establish long-running stability. Bootstrap execution access to CUDA must be checked without changing device permissions; owner SSH is the demonstrated path.

## Scientific continuity

Keep E01 independent i64 oracle and exact base-3 (ternary) / base-5 (pentary) representations; signed INT8 inputs, overflow and zero/tail semantics per P08/P10/P13. No silent saturation, cast, rounding or change in weight meaning. Existing Quintrit/BitNet CPU prepared weights and finite sessions remain the comparison baseline, not presumed transferable GPU device formats. Model quality and license gates remain separate. Synthetic shape fixtures are not licensed real-model results.

## E28 — correctness and operational proof

Start with read-only health/capability preflight and explicit bounded opt-in. Use an already admitted existing CUDA interface; if unavailable, stop for dependency/toolchain admission. No custom driver, root, permission changes, VM, nvdriver replacement or production activation. Preregister time, device memory and temperature limits conservatively against the host's measured cooling/power envelope; begin with short small-buffer jobs, stop on new Xid/PCIe/ACPI errors, thermal throttle, sustained thermal rise, SSH instability or allocation failure. Never run uncontrolled burn-in. Capture versions, device capability, logs before/after, allocation/cleanup, input hashes and complete output comparison. Exact scalar oracle agreement on ternary/pentary GEMV/GEMM, signed extrema, invalid shape/codes, accumulation bounds, irregular tails and zero-size handling. Unsupported operations must be explicit. Use independent CPU reference; no claim from mere CUDA availability. If correctness or host safety fails, stop and retain CPU path.

## Published experimental receipt

Historical unpacked and packed PTX, inert Python source, sanitized manifests, and the archival receipt are in `qualification/e28-experimental`. The previous JIT log-buffer size ABI defect means the historical executions cannot establish host safety. Do not run the archived source. The separate [corrected Python candidate](../qualification/e28-requalification-candidate/README.md) has CPU/mocked tests only and live use remains HOLD. Baseline `cdd7fb5a8223c2ede949ac7325eb6554998e8b5d`. CPU oracle sources match `28b1fd9e7b74579038af2fa2d5025217b63feaae`, so earlier numerical comparisons are preserved as historical observations, not safety qualification. The packed backend is not production-ready. The optional Rust CUDA Driver API loader applies on this baseline and remains outside the publication. E29 and E30 remain not started.

## E29 — measured crossover and prepared weights

Reuse the existing E04 synthetic projection fixtures (1024x1024, 6912x2560, 2560x6912, 2560x2560) and identical seeded weights/activations. Compare scalar and qualified CPU paths vs qualified GPU path at B=1 and selected batched sizes. Report dense-equivalent ops distinctly from actual work. Measure prepare/pack, H2D, resident GPU compute, sync, D2H, total latency, actual bytes, allocation peak, warm/cold and repeated-weight groups, median/p95 and raw samples. Thermal/power data when available, unknown not zero. Capture CPU-only and GPU-only on HP first; compare R730 separately with host and network boundary clearly labeled. Never imply host RAM is GPU VRAM. No model-specific or speedup claim without comparable evidence.

## E30 — adaptive selection design

Preserve CPU fallback. Explicit requested GPU selection is the first interface; capability, format, bounds, available memory, health and measured crossover gate any later automatic choice. Treat preparation and device-residency lifetimes, synchronization and result validation as explicit contracts. A possible policy minimizes measured end-to-end latency subject to resource and health limits; any failure must be observable and fallback semantics explicit. No public API, custom CUDA kernels, or automatic production dispatch without a reviewed decision. Adopt an existing backend, extend only with demonstrated gaps, or stop.

## Deferred cluster

R730xd CPU/RAM plus HP GPU is a medium-term heterogeneous distributed execution design. No VM or cluster installation now. Separate node memories, transfer/network/queue overhead and failure isolation are explicit; no assumed coherent shared memory, GPU PCIe extension or aggregate VRAM. A later milestone may qualify network baseline and task placement after local CPU/GPU results. This local milestone is not cluster qualification.
