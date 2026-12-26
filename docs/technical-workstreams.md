# Detailed technical workstreams

New additive workstream RUST-24 (#539), M3.G: [M3.G local GPU qualification](gpu-qualification.md). Existing CPU packages, weights, representation contracts and historical receipts are preserved; cluster deferred.
Supplemental proposal from prior research and engineering planning. Task identifiers are traceability references, not claims of completion. Repository name Computing is confirmed for documentation only; independent build/development still requires explicit GO.
### RUST-5 (#501) — M1 — Independent correctness, benchmark and baseline harness
First deliverable reproducible standalone harness, not product. Pin commits/lockfiles, seed random and real tensors; scalar i64 oracle plus overflow range proofs and exact result checks; exhaustive 125 packed base5 tuples, signed conversion, invalid codes/tails, mixed sizes/unusual strides, multithread determinism. Separate sparse reduction, GEMV batch=1 decode, GEMM prefill/batch &gt;=2. Compare same weights/activation precision, exact shapes, density, warm/cold cache with pack/transcode measured separately and included end-to-end. Count dense-equivalent MAC\*2, algorithm term count from W sparsity, hardware instructions/cycles separately (never equate). Compare scalar, Rust BitNet port, quintrit, llama.cpp/T-MAC/BitNet and appropriate oneDNN INT8 baseline when equivalent. Report median/p95, CI/repeated seeds, throughput/time, memory peak and bytes/weight incl overhead, perf counters, bandwidth, RAPL/wall energy where available. Pin physical cores, record frequency/SMT, NUMA, compiler/flags, thermal conditions and capability bits. No 200 GOPS claim unless reproduced with definition. Target machines E5-2680 v4 (AVX2) and Gold 6130 (AVX512BW, no VNNI/VBMI/AMX); only actual available nodes, fallback to isolated Ubuntu lab. Release evidence JSON/CSV; no production runtime mutation.


### RUST-6 (#502) — M2 — Multi-radix storage and scalar Rust reference
Conditional on M0/M1. Define versioned tensor blocks and scale semantics; binary/ternary/quaternary/pentary (five levels -2..2), INT4/8; pack/unpack, dense base3/base5 and simple bitplane alternatives; sparse bitmap+2-bit nonzero weights, block-sparse formats. Metadata/scale alignment included; cost model evaluates decoding vs memory. Consider two ternary planes or sign/magnitude for ±2 shift/add; compare instead of assuming faster. Rust safe APIs, explicit sizes/alignment, no allocation in inner loops, overflow and tail correctness, deterministic error handling. Preserve GGUF input rather than inventing on-disk format until necessary. Unit, property and fuzz tests with seeded fixtures.


### RUST-7 (#503) — M3 — Native kernels: AVX2 and AVX-512BW on Rust
Conditional on M0/M1. Architecture kernels use runtime feature detection with portable scalar fallback, validate required CPUID plus OS vector state; AVX2 on Broadwell E5-2680 v4; AVX512F/BW on Skylake-SP Gold 6130. Avoid VNNI/VBMI assumptions; future VNNI/AMX and NEON separately gated. Compare LUT/shuffle, multiply-add, bitplanes, shift/add, tiling & prefetch. GEMV and GEMM separate. No blanket target-cpu=native release baseline; explicit dispatch. Keep unsafe small, documented SAFETY contracts, intrinsic preconditions, overflow/alias/alignment checked and differential tests; cargo fmt/clippy/test, audit, fuzz/Miri where applicable. Benchmark vs closest OSS on matching ISA, pressure cache/L1/L2/DRAM; investigate AVX512 frequency drop.


### RUST-8 (#504) — M4 — Adaptive sparse and mixed-radix execution
Implement only validated gaps: per-block layout selection given density, quantization error, activation shape, cache and ISA; sparse masks + nonzero codes, block formats, dense fallback and lookup alternatives. Sweep 0/25/50/80/95% zeros W and activations separately, structured/unstructured, random and real tensors; verify exact output and cutoff measured, not assumed. Pin and compare tuned thresholds with held-out shapes. No claim of novel math without prior art. Cost model includes transcode/setup, metadata, memory traffic and branch overhead.


### RUST-9 (#505) — M5 — Real AI inference integration and quality
Prefer small reusable kernel crate with Candle custom op / Quintrit or mistral.rs extensions if viable; Python bindings only if research needs them. No parallel tokenizer/model runtime or unsupported custom GGUF type. Use model licenses separately and pre-register workload/quality: embeddings/document science retrieval, small ternary LLM (BitNet compatible), eventually 1B/3B/7B when available; same model/weights for exact backend comparisons, separately retrained or calibrated pentary models for quality-speed comparisons. Include decode tokens/s, prefill t/s, TTFT, latency P95, RAM, tokens/joule; fixed prompt/context/batch/output and evaluation seeds; perplexity/accuracy/retrieval quality. No extrapolation from synthetic GOPS. Quality threshold task-specific (suggest ≤1% relative on agreed metrics), show memory/energy/perf Pareto; run ablations.


### RUST-10 (#506) — M6 — Native server qualification: R730xd and R740xd
Planned not measured: two Xeon E5-2680 v4 (28 physical cores total) and two Xeon Gold 6130 (32); verified hardware availability and exact SKU, DIMM speed/channel population, OS and CPU flags before tests. AVX2 first, AVX512BW second; Gold 6130 is not VNNI/VBMI/AMX. 1 physical core, 2, 4, socket, dual socket; SMT on/off, NUMA local/remote memory, perf counters, cache misses, RAPL/socket and optionally calibrated wall power. Compare batch and latency under load; record cost per token and idle overhead. Third ISA host later if available. Ubuntu isolated native qualification only, no production mutations.


### RUST-12 (#518) — M0.A — Product functional architecture & system boundaries
Parent milestone(s) / related task IDs: #497, #500. Planning only; implementation gated by M0/M1 and applicable PAQ admission.

## Scope

Independent CPU-native low-bit tensor execution library: not a ZVD clone, not a generic replacement for a CPU or a whole LLM stack. In scope: typed tensor views, quantized/packed weights, dense/sparse codecs, scalar reference, SIMD kernels, planner, execution session, evidence. First product milestone: exact Y=W×X (W\[M,K], X\[B,K], Y\[B,M]); GEMV for B=1 and GEMM for B&gt;1, optional scaling in explicit separate phase. Matrix layouts/stride/alignment and accumulation semantics must be contractual. Secondary operations (sum/reduction, dot) for correctness/bench only unless needed by use case. ZVD audit identifies compute vs separate stream/storage/router/CLI/benchmark modules. Sources: accelerator blob 62998758992f09e2f6505a3a1bb85bc5442561bb; integration suite b00bf831304072030b9c9382ec5717d692fd7ae5; codec 84a62b35d0ef8ef7d5f64094e90fe32f6e2b4871; router 73ea121c564f380be4bb573eef21b036250abff2; datacenter node 4f19830d12644701d4745a418f2985adf9823682. Reference only, no translation/derivative code. Out of first product: proprietary routing/geometric vault/file protection/crypto, new model architecture/training framework, tokenizers/graph runtime, cluster scheduling/network transport, Symfony/UI, GPU, new disk format and full distributed platform. Not a claim of ASIL or safety certification.

## Pipeline

External tensor/metadata -&gt; typed admission (shape/layout/limits) -&gt; optional weight quantization (separate accuracy gate) -&gt; codec pack (offline/load-time) -&gt; prepared immutable weights -&gt; execution plan (ISA/density/shape/workspace) -&gt; executor (one/multi core, partitioning) -&gt; kernel (exact scalar or SIMD) -&gt; integer accumulation -&gt; optional scaling/output -&gt; result/report. Metrics and policy are outside inner loop; benchmark/instrumentation consumers not tensor math. Public library first; CLI second; upstream framework integration only once useful.

## Acceptance

Functional decomposition, IO/lifecycle/ownership, explicitly scoped interfaces and invariants, dependency graph, error model, non-goals, mapping to macro M0-M7. ADR reviewed before implementation.


### RUST-13 (#519) — M0.B — Canonization/Gating/Inspecting Rust profile admission
Parent milestone(s) / related task IDs: #425, #500. Planning only; implementation gated by M0/M1 and applicable PAQ admission.

## Verified upstream contracts (read-only 2026-12-17)

canonizating README blob c59dee02d7fc70b59562124be6a68de78fea22c8; master issue [https://github.com/smartresponsor/canonizating/issues/9](https://github.com/smartresponsor/canonizating/issues/9): one architecture multi-language; Phase A parity before Phase B; PAQ-5/#418 and PAQ-6/#419 remain open. Rust M11 reserved until native scope exists. Gating README blob 0f3174fac11a0c0770de0baf2189a0eaacbe7c58; [https://github.com/smartresponsor/gating/issues/26;](https://github.com/smartresponsor/gating/issues/26;) docs/canon-rule-contract.md confirms Rust deferred, role-first Canon001, subject placement Canon004, component role Canon006, no alternative taxonomy Canon019; no duplicate Canon IDs; exact per-profile enforcement and evidence; native tools for commodity checks. Inspecting README blob ce5f390f94b149d907d15d0c751902244c08bc18 + INDUSTRY\_QUALITY\_GUIDANCE.md: advisory SOLID/typed boundaries/size/cohesion/tooling/failure/coverage; current analyzers PHP/Python/TS/JS, no Rust claimed.

## Design

Inventory actual active rule applicability, target-agnostic vs PHP-only; map Common invariants to Rust candidate evidence, preserve IDs and profiles. Rust-native canonical semantic role-first singular snake\_case module roots, no /src/Domain/, no layer taxonomy domain/application/infrastructure/ports/adapters, no artificial interface mirrors, no empty dirs. Define vocabulary based on real product, allow native module/visibility/function/struct/trait idioms; no PHP namespace in Rust, Symfony default App namespace only in optional control plane. Canon normative; Gating hard pass/fail; Inspecting independent advisory. Do not add new profile/rules before existing paired phase acceptance; use explicit pending proposal and local Rust checks, not pretend canonical pass. No modifications to governance repositories in planning turn.

## Deliverables

ADR/role map, proposal for applicable rules and parser inventory (e.g. syn AST + cargo metadata with no consumer code execution in inspections), positive/negative fixtures, profile-specific evidence schema, native quality tooling declaration, paired version/pin, calibration/no orphan IDs and rollback; cross-reference PAQ-12/#425, PAQ-5/#418, PAQ-6/#419, PAQ-14/#465. Later normal reviewed signed PRs only when gate qualifies.


### RUST-14 (#520) — M0.C — Rust architectural patterns, module and dependency contract
Parent milestone(s) / related task IDs: #497, #500. Planning only; implementation gated by M0/M1 and applicable PAQ admission.

## Pattern policy

Functional core with imperative shell (descriptive, NOT mandatory Ports & Adapters); data-oriented design (contiguous buffers, tiling, SoA when measured); type-driven Rust (newtypes/enums, slices, lifetimes, ownership, Result, checked sizes); composition/trait-based polymorphism only at real variation points, static dispatch/generics in tight kernels, runtime enum/function table for ISA once per plan; SOLID as contextual design review, not OOP class templates. SRP at cohesive module boundary; OCP for codecs/kernels; LSP equivalent semantic invariants; ISP minimal traits; DIP at planner/executor/orchestration only, no virtual dispatch or allocation inside hot loops. No mandatory DI container, service locator, inheritance, DDD, actor/microservice, forced repository/DTO per operation. Minimize dependencies and unsafe.

## Proposed structure (not canon-approved yet)

Start one library crate: Cargo.toml, Cargo.lock if binary/workspace, rust-toolchain.toml, README, AGENTS (canon projected), src/lib.rs; semantic role candidates src/contract/ (typed API), src/tensor/ (validated views/shape/layout), src/codec/ (packing formats), src/quantizer/ (weights/scales), src/kernel/ (scalar, avx2, avx512bw as relevant), src/planner/ (dispatch/cost), src/executor/ (lifecycle/scheduling/workspace), src/diagnostic/ (report/metrics out of hot path). Names and role tokens subject to M0.B Canon001/004/006/019 crosswalk. No empty placeholder dirs; initially flat modules if sufficient, extract crates only when consumer/lifecycle requires. Rust-native src/bin/ for thin CLI if accepted; tests/, benches/, examples/ only with actual content. Generated .gating/.inspecting according to upstream ownership. Core cannot import CLI, framework, benchmarking, files/network. Tensor/contract independent; codec and quantizer depend on contracts; kernel only typed tensor/prepared weight + workspace; planner chooses independently of kernel internals; executor composes planner/kernel, diagnostics consumes report; CLI calls public API, framework calls API, never inverse. Public re-exports deliberate, internal pub(crate), no cyclic deps or glob exports by default. Measure rationale before splitting.

## Acceptance

Dependency graph (allowed/forbidden edges), review module responsibilities; ADRs on representation, dispatch, error and lifetime; static inspection limits documented, no unqualified style hard gate. Explicit naming/structure proposal to upstream, no code scaffold now.


### RUST-15 (#521) — M1.A — Typed public IO, lifecycle and numerical semantics
Parent milestone(s) / related task IDs: #501, #502. Planning only; implementation gated by M0/M1 and applicable PAQ admission.

## Input contracts (working conceptual names, not final API)

TensorView: immutable borrowed bytes or typed slice + dtype, dimensions, layout/strides, endianness if serialized. WeightSpec: M,K, format, per-tensor/per-row/group scales, quantization metadata and sparsity pattern; support external pre-quantized weights separate from conversion of FP32/BF16. ActivationView: B,K, initially i8, legal stride/tails; options: threads, requested/auto ISA, limits, reproducibility, output mode. Output view mutable and nonoverlapping; optional library-owned output wrapper outside hot path. API phases validate/prepare, plan, execute. Caller retains data ownership; prepared weights immutable and shareable; workspace exclusive per execution. Explicit bounded resources and checked arithmetic for buffer lengths, dimensions, scale values; reject NaN/infinite/out-of-range input where applicable. No silent saturating/wrapping unless documented selected semantics; exact i64 oracle and validated fast i32 bounds, widened accumulation or error. No mutation of input. Preserve deterministic output where integer exact; floating output tolerance defined separately.

## Output contracts

Y \[B,M] typed i32/i64 accumulator initially; scaled float output later, metadata layout and applied quantization/scale. Execution receipt optional: chosen ISA/kernel/format, shape/density, bytes, workers, timing/energy availability, fallback reason, status, version. Typed Result errors: invalid shape, unsupported dtype/format/ISA, malformed packed data, overflow, resource limit, cancelled/worker, I/O at external layer only. Never return fake zeros/OK when rejected. Partial output semantics explicit (result invalid on failure, optional atomic wrapper). No panic across public boundary for malformed user input; allocation policy/fallibility and out-of-memory limitations documented. No public FFI until needed.

## Verify

Scalar golden vectors, length/stride/alias boundary, zero-size policy, tails, malformed formats, max/min INT8, overflow proofs, negative tests, property tests; public API doc examples.


### RUST-16 (#522) — M2.A — Quantization and mathematical representation spec
Parent milestone(s) / related task IDs: #502. Planning only; implementation gated by M0/M1 and applicable PAQ admission.

Separate mathematical levels from encoding (five trits != pentary). Declare signed binary two states, ternary {-1,0,1}, four-level alphabet chosen from actual model requirements, pentary {-2,-1,0,1,2}, INT4/INT8; bit-width and rounding/tie policy, clipping, outliers, group size, scale precision, zero-point policy. Distinguish exact lossless repacking of already quantized values and lossy floating-&gt;discrete conversion. Quantization calibration in Python offline where needed, pass typed parameters to Rust. Compare exact integer output given discrete inputs independently of quality of quantization. Start with externally provided ternary and pentary tensors, do not assume pretrained model fits. Define bytes/payload + metadata, not theoretical entropy as actual memory. Acceptance: exhaustive alphabet encode/decode cases, deterministic calibration/test vectors, precision/error distributions on actual weights, independent PyTorch/NumPy oracle; format version compatibility.


### RUST-17 (#523) — M2.B — Dense and sparse codecs, memory accounting and prepared weights
Parent milestone(s) / related task IDs: #502. Planning only; implementation gated by M0/M1 and applicable PAQ admission.

Candidate encodings independent of proprietary implementation: ternary base3 and 2-bit storage; pentary base5 triple per byte and simple bitplanes/shift-friendly alternative; 1-bit presence mask + 2-bit nonzero pentary code; block sparse alternative benchmark. Versioned in-memory block header, row/column/tile boundaries, tail policy, scales, offsets, align/padding, density metadata; invalid encodings rejected. Checked build/parse sizes, cap allocations, canonical shape/byte order, no ignored trailing bytes, exact roundtrip for all valid levels. Compute bytes/weight incl headers, masks, padding, scales, indices. Immutable prepared weight object allows amortized reuse, no dynamic decode allocations in inner loop. Retain GGUF/safetensors inputs via existing vetted loader, postpone custom disk format. Acceptance: exhaustive 125 base5 combos and invalid codes, property/fuzz tests over malformed metadata, boundary/tails and random tensors; no copying proprietary layouts or identifiers.


### RUST-18 (#524) — M3.A — Scalar reference, GEMV/GEMM kernels and SIMD dispatch
Parent milestone(s) / related task IDs: #503. Planning only; implementation gated by M0/M1 and applicable PAQ admission.

Implement independent portable scalar i64 reference, then fast scalar with overflow policy; x86\_64 AVX2 (Broadwell) and AVX512F/BW (Skylake-SP) where stable Rust support/toolchain allows; fallback mandatory and distinguish exact CPUID + OS vector state. Evaluate LUT/shuffle, multiply/add, bitplanes, signed arithmetic, shift/add ±2, contiguous/tiled layouts; choose measured winners. No VNNI/VBMI/AMX assumptions on Gold 6130; future lanes separately gated. API receives validated typed views, prepacked weights and scratch; no file I/O, allocation in inner loop, logging, dynamic trait dispatch per element or locks per MAC. Tail handling, negative input, accumulator overflow and no illegal instructions on AVX2-only host. Intrinsics isolated in minimal documented unsafe leaf modules with safe checked wrappers; use Rust native stable tooling or explicit owner-approved exceptions. Differential exact test against oracle for each ISA including random/edge matrices; disassembly/perf verification, no unsupported instructions on fallback, measured cycles/element. No broad unsafe policy as substitute for correctness.


### RUST-19 (#525) — M3.B — Execution sessions, workspace and multi-core scheduling
Parent milestone(s) / related task IDs: #503, #506. Planning only; implementation gated by M0/M1 and applicable PAQ admission.

Separate kernel math from executor. Session owns prepared weights (immutable shared), worker policy and bounded scratch; per-call mutable output/workspace; no global mutable state, no nested thread oversubscription. Persistent worker pool or existing Rayon compare single/multi-thread; partition disjoint rows/batch with deterministic writes; CPU affinity/NUMA optional outside kernel. Define cancellation at tile/batch safe points; thread count/CPU detection and fallback reasons, worker errors propagated, bounded queue only if API actually asynchronous. No networking or daemon in MVP. Test races, determinism vs 1T, repeated execution with reused workspace, no allocation in warmed inner loop (instrumented), resource limits and safe partial output. Benchmark threading overhead for small shapes before automatic parallelism.


### RUST-20 (#526) — M4.A — Adaptive planner and kernel cost model
Parent milestone(s) / related task IDs: #504. Planning only; implementation gated by M0/M1 and applicable PAQ admission.

Planner receives validated shape, weights format/density, activation dtype, ISA features, thread policy and memory constraints. Produces immutable execution plan: chosen kernel/representation, tile/work partition, scratch budget and estimated cost. Plan cache (optional) keyed by shape/format/ISA/version and policy, not pointers to stale data; invalidation explicit. Use small decision table before autotuning; objective latency/memory/energy and deterministic fallback. Candidate comparison includes decode/unpack overhead, memory/metadata cost, cache regime and actual sparsity structure; choose separate GEMV/GEMM path. Measure 0/25/50/80/95% density cases for W and X separately; avoid assuming sparsity gain. Test rule determinism, unsupported ISA, cache invalidation, canonical fallback and no hidden conversion. Hold-out tensors, target data, compare strongest OSS baseline and static format. Profile-based tuning is an offline R&D tool, not runtime mandatory.


### RUST-21 (#527) — M5.A — Thin product shell, CLI and upstream integration
Parent milestone(s) / related task IDs: #505. Planning only; implementation gated by M0/M1 and applicable PAQ admission.

Independent Rust library is core product; CLI only parse args/read files/call API/format report with explicit exit status. Proposed commands bench, inspect-capabilities, verify, run-matmul (names illustrative); input NPZ/safetensors/GGUF via vetted libraries as applicable plus deterministic fixture; JSON metadata/evidence and typed tensor binary output with file ownership documented. Example adapter-free framework custom operator for Candle or Quintrit/mistral.rs extension using normal library API; no duplicate tokenizer, KV cache, graph engine, HTTP server or proprietary format in MVP. Python optional bindings (pyo3) only with demonstrated research need; safe lifetimes/copy semantics, GIL release where valid; no FFI unless necessary. Symfony control plane later only for fleet management, default App namespace, no numerical kernel code. Test CLI invalid input and exit codes, deterministic report schema, integration with at least one upstream model, compatibility version/ABI if externally exposed.


### RUST-22 (#528) — M1.B — Evidence, benchmark pipeline and quality inspection
Parent milestone(s) / related task IDs: #501, #425. Planning only; implementation gated by M0/M1 and applicable PAQ admission.

Evidence harness external to core: exact frozen source/model versions, Cargo.lock/toolchain, CPU/CPUID/OS/NUMA, affinity/SMT/clock/thermal, input seed/shape/density/precision and output digest, latency median/p95 samples, effective dense-equivalent MACs vs algorithm terms vs hardware perf instructions, bytes moved and physical memory incl metadata, warm/cold & packing separate, RAPL/wall power when available (unavailable not zero), scaling per core/socket, AI prefill/decode t/s, tokens/joule and quality metrics. Schema-versioned JSON/CSV with exact provenance, no marketing GOPS without definition. Criterion or equivalent only if admitted; cargo fmt --check, clippy, tests/doc tests, proptest/fuzz, Miri where applicable (scalar/unsafe simulation limits), sanitizers if toolchain supports; cargo audit/deny SBOM/NOTICE. Gating consumes deterministic architecture/scope/contract findings only after Rust profile qualified. Inspecting Rust proposal independent AST/inventory for typed-boundary, misplaced runtime logic, oversized/cohesion, silent errors/placeholder, unsafe scope and evidence coverage; advisory findings contextual, missing selected evidence=incomplete, no target code executed by scanner. Do not reimplement commodity lint. Acceptance: same workload/precision on same host and pinned baseline; raw samples and comparison artifact reproducible.


### RUST-23 (#529) — M6.A — Acceptance waves and economic/product proof
Parent milestone(s) / related task IDs: #506, #507. Planning only; implementation gated by M0/M1 and applicable PAQ admission.

Wave A local isolated scalar+AVX2 if available; Wave B actual R730xd E5-2680 v4 1/2/4/socket/dual socket; Wave C R740xd Gold 6130 AVX512BW+AVX2 comparison with NUMA and AVX512 freq observation; Wave D real model embeddings/document science and small LLM, 1B/3B/7B only if available; Wave E optional newer ISA/ARM. Distinguish tests vs synthetic microbench vs end-to-end quality. Pre-register target ≥1.5x or economically meaningful memory/energy advantage, stretch 2x; 30% energy reduction target, task-specific quality tolerance suggested ≤1% relative; exact integer correctness nonnegotiable. If existing OSS meets goals adopt/contribute rather than standalone rewrite. If no measurable gain terminate R&D branch; if gain narrow product scope and name with owner. Calculate cost per million tokens using measured wall energy and stated electricity/hardware assumptions (not guessed). No production activation/payment/host change; qualify hardware only when available and approved.