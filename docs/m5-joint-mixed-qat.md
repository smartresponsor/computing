# Joint mixed QAT 72→96 — fixed 5.085% projected savings

Complete: 48/48 additional steps across two matched arms, 24/24 checkpoint segments, 6/6 holdout modes; 48 new disjoint WikiText2 windows / 3,072 teacher positions per arm, two windows per update. Exact stitched QAT72 weights and AdamW state from original parameter-specific arms, 210/210 initial code/scale/ratio hashes per arm match parent exports. No GPU, new runtime or production activation. Preregistered `752e10299eca70e6685c7e68d67c1b83e2a4027b`; selection frozen before evaluation `48faaf6080af4d8bf259016cc7d3eaec222d6151`. 128 fresh LAMBADA documents / 10,492 scored tokens; same inputs for all six.

| Mode | PPL | Token top1 | Projected tensor bytes |
|---|---:|---:|---:|
| reference | 26.5732 | 37.286% | 269,030,016 |
| prior-int4 | 32.1065 | 34.884% | 113,095,296 |
| int4-72 | 33.2387 | 35.265% | 113,095,296 |
| int4-96 | 32.7061 | 35.103% | 113,095,296 |
| mixed-72 | 38.8941 | 32.835% | 107,344,675 |
| mixed-96 | 37.8629 | 32.835% | 107,344,675 |

**Mixed-recovery gate PASS:** −2.65% PPL (95% CI −3.26..−2.04%), top1 unchanged (CI −0.366..+0.359 pp). Matched INT4 continuation also improves PPL −1.60% (CI −2.09..−1.11%), token top1 −0.162 pp, CI crosses 0. Relative mixed/INT4 PPL gap narrows 1.07% (95% CI 0.48..1.63%). Joint optimization works, but the gain is small. Mixed96 vs INT4-96 PPL +15.77% (CI +14.48..+17.06%), top1 −2.268 pp; vs stronger prior INT4 PPL +17.93% (CI +16.14..+19.89%), top1 −2.049 pp. All three near-quality gates FAIL; practical gate FAIL despite exactly 5,750,621 B (5.0848%) projected saving, including the 27-byte format map. Results not actual model memory/latency/energy measurements.

Inference: matching optimizer continuation and joint updates reduces loss but does not recover competitor quality at the selected 5% byte budget. Repeated short QAT on the same general training corpus and architecture is yielding limited recovery; cannot extrapolate convergence or reject pentary universally. Consider a materially different design: group-level allocation with explicit sidecar accounting, higher-data calibration and quantization-aware training of the fixed selected layout; robust independent task evaluation and strong INT4 comparator. Do not simply repeat another short continuation without new hypothesis. Keep prior results and negative gates.

[Protocol](../qualification/m5-joint-mixed-qat/PROTOCOL.md), [receipt](../qualification/m5-joint-mixed-qat/receipt.json), [verifier](../qualification/m5-joint-mixed-qat/verify_receipt.py).
