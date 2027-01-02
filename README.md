# Computing
CPU-first low-bit and adaptive heterogeneous numerical computing R&D, with Rust as the candidate implementation language.

**Status: planning baseline; E01 oracle harness merged, E02 Quintrit qualification and E03 BitNet baseline executed under owner GO on 2026-12-19; a bounded existing-backend integration prototype is authorized; custom kernels and other implementation remain HOLD** (see [Owner decisions](docs/owner-decisions.md)). No released library, lab benchmark results, performance claims, or open-source license decision yet. This repository records research and proposed engineering contracts, not a promise to build a competing engine.

The CPU research baseline is preserved. Historical E28 unpacked and packed sm_75 PTX, inert Python source (DO NOT RUN), and sanitized receipts are archived at [qualification/e28-experimental](qualification/e28-experimental/RECEIPT.md); see [M3.G GPU qualification](docs/gpu-qualification.md). The separate [corrected candidate](qualification/e28-requalification-candidate/README.md) is offline-only pending owner qualification. The packed backend is not production-ready, and this repository contains no measured speedup claim. Distributed execution remains a medium-term direction.

**Current R730 research scope (2027-01-01):** [continuation of consumer CPU-first single-inference research](qualification/e22-portable-benchmark/single-stream-amendment-20270101.md). Carry forward measured Gold CPU/GPU evidence; determine useful physical-core scaling and the evidence-based CPU/GPU decision boundary. Virtualization is only an optional measurement control. Live execution remains HOLD.

Research goal: establish whether selected low-bit tensor representations and CPU kernels offer demonstrable value on commodity and older server CPUs, at equivalent quality, relative to the best existing libraries. Prefer adoption or upstream contribution where sufficient.

- [Current implementation status and specification crosswalk](docs/implementation-status.md)
- [Backend integration prototype](prototype/README.md)
- [Architecture and numerical contracts](docs/architecture.md)
- [Research and provenance](docs/research.md)
- [P01 source audit & provenance](docs/p01-source-provenance.md)
- [P02 competitive inventory](docs/p02-competitive-inventory.md)
- [P03 IP & supply-chain admission](docs/p03-ip-supply-chain.md)
- [P04 product boundary specification](docs/p04-product-boundary.md)
- [P05 architecture governance crosswalk](docs/p05-canon-crosswalk.md)
- [P06 Rust design conventions](docs/p06-rust-conventions.md)
- [P07 preliminary build/reuse decision](docs/p07-preliminary-decision.md)
- [P08 numerical API contract](docs/p08-numerical-api-contract.md)
- [P09 benchmark protocol pre-registration](docs/p09-benchmark-protocol.md)
- [P10 scalar oracle & reference harness design](docs/p10-oracle-verification-plan.md)
- [P11 lab and host plan](docs/p11-lab-hardware-plan.md)
- [P12 quantization specification](docs/p12-quantization-specification.md)
- [P13 representation specification](docs/p13-representation-specification.md)
- [P14 kernel architecture design](docs/p14-kernel-architecture-design.md)
- [P15 executor design](docs/p15-executor-design.md)
- [P16 planner and adaptive policy design](docs/p16-planner-design.md)
- [P17 integration boundary design](docs/p17-integration-boundary-design.md)
- [P18 real-model validation design](docs/p18-real-model-validation-design.md)
- [E02 Quintrit qualification receipt](docs/e02-quintrit-qualification.md)
- [E03 BitNet baseline receipt](docs/e03-bitnet-baseline.md)
- [E04 integrated backend screen](docs/e04-backend-screen.md)
- [E04 prepared-weight reuse](docs/e04-prepared-weights.md)
- [E04 finite independent groups](docs/e04-finite-session.md)
- [E04 model-shaped projections](docs/e04-model-projections.md)
- [E28 GPU correctness qualification scope](docs/e28-gpu-correctness-scope.md)
- [Benchmark and qualification plan](docs/qualification.md)
- [Roadmap and decision gates](docs/roadmap.md)
- [Machine-readable work packages](docs/backlog.json)
- [Governance and risk](docs/governance.md)

Computing is the repository name, not a frozen product or crate name. The initial repository contained documentation only; the independent oracle and the bounded integration prototype are now research code. Research source licenses and model terms must be verified before any dependency is admitted. No proprietary third-party code is authorized.
