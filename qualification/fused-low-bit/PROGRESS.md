# Fused low-bit research — live progress (2026-12-29 UTC)

The [F1/F2 historical result](README.md) and its original checksums remain unchanged. Its HOLD decision was superseded only for the independently preregistered F3 GPU hypothesis. Vikunja #548 / GitHub #36.

**4/7 research stages closed (57%, not product readiness).**

|Stage|Status|Decision|
|---|---|---|
|F0|Registered|Frozen inputs and evidence boundaries.|
|F1|Closed|Exact scalar decode; dense19 costs more CPU time.|
|F2/F2b|Closed|Exact SIMD; CPU local dense candidate did not meet performance gate.|
|F3|Closed — PASS|[Final qualification](f3/matrix/FINAL-QUALIFICATION.md): all 48 pairs, 96 GPU launches, all exact; blocks8 kernel median improved 23.5–56.9% across 4 cells.|
|F4|Closed — exact PASS, practical gate FAIL|[Matched host-output result](f4/RESULT.md): GPU warm API slower than prepared CPU in all four cells; reuse audited GPU data, 512 exact new CPU calls, no new GPU run. Gold experimental scope closed.|
|F5|Pending R730 P11/E22|Physical core/thread and NUMA placement vs throughput/latency.|
|F6|Pending R730|Independent concurrent sessions, not operator batch size.|
|F7|Pending R730|Memory capacity, watts/energy if measurable, price and throughput per agent. Decision report and stop.|

Scientific/engineering scope: two frozen real-model-derived matrices, two batch sizes, 3 GPU repeats per arm. No end-to-end model-quality improvement, generalized GPU superiority, or production-readiness claim. F3 kernel-only signal is positive; warm full API latency did not improve similarly. F4 closed with a negative practical result; no indefinite Gold optimization. Next: R730 readiness and F5. Preserve the existing R730 plan and keep the CPU-vs-GPU comparison within identical arithmetic and evidence boundaries.


## Current scope clarification (2027-01-01 America/Chicago)

The table above preserves the historical phase record. [Current F5/E22 scope](../e22-portable-benchmark/single-stream-amendment-20270101.md): continue the consumer CPU-first hypothesis using the original measured Gold CPU/GPU evidence, one agent / one inference sequence, scale allocated physical cores on R730xd, and identify when GPU investment is justified at equivalent workload and quality. A matched native-versus-VM comparison is an optional methodological control only. F5 is pending; F6 concurrent sessions are deferred/out of scope (not closed). F7 may examine single-stream resources under a separate grant. No new timings or completion claim; live execution remains HOLD. F1-F4 are unchanged.
