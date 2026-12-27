# M3.G — Local GPU qualification and adaptive execution

Status: research in progress; first two supervised CUDA cases passed, full E28 pending. RUST-24 / Vikunja #539.
Baseline: master 05bcf26bec91ad1b48b7f7b51c4c6b33c1d24961 (P18 merged in PR #29).
E28 Stage 1 passed two owner-authorized packed CUDA GEMV fixtures on GTX 1650 Max-Q (ternary [157,40] and pentary [506]); see the [verified receipt](../qualification/e28-external-supervisor/README.md#first-two-supervised-cuda-cases--pass-2026-12-27-utc). `LIVE_SUPERVISION_ENABLED` and production readiness remain false; the one-time experiment is consumed. E29 and E30 remain not started. Existing bounded owner GO exceptions and the global HOLD default are unchanged. No new crates.io dependencies or production changes.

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

## E29 — measured crossover and prepared weights

Reuse the existing E04 synthetic projection fixtures (1024x1024, 6912x2560, 2560x6912, 2560x2560) and identical seeded weights/activations. Compare scalar and qualified CPU paths vs qualified GPU path at B=1 and selected batched sizes. Report dense-equivalent ops distinctly from actual work. Measure prepare/pack, H2D, resident GPU compute, sync, D2H, total latency, actual bytes, allocation peak, warm/cold and repeated-weight groups, median/p95 and raw samples. Thermal/power data when available, unknown not zero. Capture CPU-only and GPU-only on HP first; compare R730 separately with host and network boundary clearly labeled. Never imply host RAM is GPU VRAM. No model-specific or speedup claim without comparable evidence.

## E30 — adaptive selection design

Preserve CPU fallback. Explicit requested GPU selection is the first interface; capability, format, bounds, available memory, health and measured crossover gate any later automatic choice. Treat preparation and device-residency lifetimes, synchronization and result validation as explicit contracts. A possible policy minimizes measured end-to-end latency subject to resource and health limits; any failure must be observable and fallback semantics explicit. No public API, custom CUDA kernels, or automatic production dispatch without a reviewed decision. Adopt an existing backend, extend only with demonstrated gaps, or stop.

## Deferred cluster

R730xd CPU/RAM plus HP GPU is a medium-term heterogeneous distributed execution design. No VM or cluster installation now. Separate node memories, transfer/network/queue overhead and failure isolation are explicit; no assumed coherent shared memory, GPU PCIe extension or aggregate VRAM. A later milestone may qualify network baseline and task placement after local CPU/GPU results. This local milestone is not cluster qualification.
