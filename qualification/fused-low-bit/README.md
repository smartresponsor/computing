# F1–F2 result: dense weight format / operator cost

Vikunja #548, GitHub #36. Registered F0 protocol 9e7c701a6b0bc067f8ed3cd486be720880f0ee67. Closed M5 quality decision unchanged.

## Outcome
F1 and F2 passed exact correctness; the preregistered performance continuation gate did not pass. F3 live CUDA and F4 cross-device comparison are HOLD (not failed GPU runs); F5–F7 R730 capacity/economics remain a distinct E22/P11 lane. Stop this Gold candidate rather than tune indefinitely. New GPU experiment would require a distinct prospective justification, controls and owner admission; cannot conclude GPU fusion does not work.

F1 scalar pinned CPU0 (not exclusive), GCC 13.3.0. All 106,168,320 digits in 1,658,880 real frozen groups matched the historical strict reference. All seven rotating repeats retained. Strict22/strict19 85.046/155.005 ms (1.823x in this run; historical separate 2.321x). LUT22/LUT19 54.605/77.063 ms (1.411x). The code-only storage savings remain 13.64%. This narrows the scalar decode penalty, not an end-to-end inference result.

F2 explicit AVX2 group-local decode + dot (small 64-digit stack buffer; no full intermediate weight buffer). SIMD dot arithmetic is exact for digits 0..4 and signed int8 activations; no saturating intermediate range, 5,376 dot fixtures including extreme and random inputs, full-stream identity, exact scaled integer oracle in every timed vector and warmup. Each shape 7 rotating timed rounds; 1 all-arm warmup. All 160 F2 output vectors passed (140 timed, 20 warmup), F1 140 timed vectors. Scale preprocessing is shared and excluded; scale FP16 converted exactly to units of 2^-24, not a model's floating-point inference pipeline.

| M x K, batch | SIMD materialized22 ms | materialized19 ms | predecoded ms | local22 ms | local19 ms |
|---|---:|---:|---:|---:|---:|
| 576x1536x1 | 0.517 | 0.545 | 0.075 | 0.517 | 0.710 |
| 576x1536x4 | 0.653 | 0.710 | 0.243 | 0.704 | 0.868 |
| 1536x576x1 | 0.482 | 0.563 | 0.110 | 0.527 | 0.714 |
| 1536x576x4 | 0.658 | 0.721 | 0.258 | 0.716 | 0.877 |

Dense group-local SIMD 22.5–37.3% slower than group-local group22, and 21.6–30.2% slower than dense materialized. No shape/batch within 10% of group-local group22; no dense-local improvement >=10% vs dense materialized. Hence STOP at F2. Materialized dense group19 with SIMD was only 5.5–16.7% slower than materialized group22; prepared execution remains faster here. This suggests separating storage encoding from execution encoding, not a fundamental impossibility of better fusion. Only two same-size, different-orientation real matrices, one CPU, synthetic int8 activations, no memory contention/energy measurements, no actual GPU or model-quality claim; do not generalize to server concurrency. Latency medians are ratios of medians, not paired confidence estimates.

## Reproduction / custody
F1 exact measured source at bcdcee67163488bb2c17313c8e801bb0d0e09d41 (the later F2-only entry-point macro changes its source SHA but not default entry semantics). F2 uses same decoders and oracle with explicit SIMD and the same input hashes. Raw source data frozen local: /home/alex/smartresponse/computing-research-scale-fp16-20261228.7VCI7w/pentary.{codes,scales-fp16}.bin and /home/alex/smartresponse/computing-research-pentary19-20261228.J4Rbjo/pentary.codes19.bin. Source SHA256, binary SHA256, raw logs, all sample timings, preparation times, and exact pinned input hashes in receipts; source streams rehashed before F1. No raw model data added to Git. Original binaries/logs retained outside Git at receipt locations. Reproduce by verifying input hashes against F2 receipt, compiling respective source with pinned flags, and running three input paths (old22,new19,FP16) on CPU0. Benchmark output format columns in receipt; raw ns. Resident buffers, not true cold file IO. No runtime or master changes.
