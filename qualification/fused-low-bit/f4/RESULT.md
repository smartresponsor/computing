# F4 — matched full host-output operator: exact PASS, practical gate FAIL

Preregistered before timed run: 1631602144e186eb0de87189f3341d8fcfd4e06a. **No fresh GPU launches**; reused all 48 independently audited F3 pairs. New CPU experiment on Gold i7-9750H: single pinned logical CPU0 (not exclusive, SMT sibling 6), same 16 F3 fixtures and exact 64 files rehashed before/after. 112 measured first/warm pairs each in group-local and prepared AVX2 routes (448 calls) + 64 warmup calls, 512 exact calls total, 1,351,680 verified i64 values. All CPU results matched independent frozen CPU bytes; 128 SHA digests (112 measured) match exact F3 weight+scale combined hash. CPU code used existing F2b decoders and SIMD; strict C/Rust compilation; initial C compile rejected two unused inherited helpers, removed before registered timed run, failure log retained. No timing runs discarded.

## Warm medians (ms)
|Cell|CPU prepared best ms|CPU local blocks8 ms|GPU launch+sync ms|GPU driver phase sum ms|GPU warm API ms|GPU API / CPU best|
|---|---:|---:|---:|---:|---:|---:|
|1536x576-b1|0.093|0.774|0.036|0.186|6.799|72.7x|
|1536x576-b4|0.276|0.937|0.073|0.290|7.424|26.9x|
|576x1536-b1|0.100|0.784|0.043|0.180|7.732|77.1x|
|576x1536-b4|0.232|0.772|0.054|0.216|7.686|33.2x|

Practical decision: all four cells fail the preregistered GPU warm API <= 90% of best prepared CPU criterion. Same-layout CPU local blocks8 also faster (GPU API is 7.9–10.0x slower); against best prepared CPU GPU API is 26.9–77.1x slower. The GPU launch+sync alone is faster, but sum of measured driver phases (allocations, H2D, launch+sync, D2H, free) alone already exceeds the best prepared CPU medians in these four host-returned cells. A GPU device-resident chain has different transfer/synchronization boundaries and was not measured here. Do not generalize from this implementation or workload to GPUs, whole layers or end-to-end LLM inference.

## Isolate known custody overhead; sensitivity only
|Cell|CPU prepared8 + separately measured SHA ms|GPU warm API ms|SHA-alone ms|GPU API residual ms|
|---|---:|---:|---:|---:|
|1536x576-b1|2.364|6.799|2.261|6.593|
|1536x576-b4|2.497|7.424|2.213|7.134|
|576x1536-b1|2.398|7.732|2.257|7.552|
|576x1536-b4|2.363|7.686|2.132|7.470|

Source confirms F3 computes SHA256 over combined packed weights + scale units on each call, including warm. The separately run exact Rust SHA benchmark (optimized standalone, same Gold CPU and combined bytes) validates the digest and estimates 2.13–2.26 ms for blocks8, not simultaneous with GPU calls. Adding the independently measured hash median to CPU prepared8 is a deliberately conservative sensitivity, not a matched timed operation or proof of the precise GPU phase cost. GPU unallocated residual remains ~6.59–7.55 ms; do not attribute all residual to hash, nor subtract SHA to claim a measured optimized GPU. Separate cold host prep, strict CPU oracle, context creation, transfers, pair wall, guard/cleanup and raw min/max per arm in receipt. CPU first call is not disk-cold; GPU context is fresh. Different clocks/platform threads and 7 CPU vs 3 GPU reps, no confidence intervals or power comparison.

## Decision and boundary

F3's positive compressed-layout kernel result remains valid; F4 shows it does not translate into a practical advantage for small isolated host-to-host integer operators in the qualified current Gold implementation. Keep compact weights as storage representation, use prepared CPU execution for these host-returned cases, and reserve GPU selection for sufficiently amortized/device-resident workloads that have actual measured advantage. Do not run further Gold tuning to rescue this result. Move to R730 P11/E22/F5–F7 to establish actual CPU socket/core/NUMA and concurrent independent agent capacity, with latency/RSS/bandwidth/energy/cost where measurable. No model-quality, generic CPU/GPU superiority or production claim. Source, raw logs, pinned metadata and receipt retained here; model payloads/binaries remain outside Git.
