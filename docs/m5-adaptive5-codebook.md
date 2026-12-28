# M5 — matched activation-aware nonuniform five-level codebook

Preregistration 45d250731416814c05b8ccdefc909da1dc6f315a. Seven fit batches (210/210 matrices) succeeded. Two transport connection errors when attempting batch150 and one before freeze, independently confirmed no process/file/selection had been created before retry; no duplicate fit or inference. Frozen exact physical codebook selection signed and pushed before holdout at 949ea310aba28bf220f9e0482d068543fb0bf333; SHA-256 b720246b0b90b9cb50e87518b495280b1ef0cee4e531e87a2cd7b453e7236621. [Protocol](../qualification/m5-adaptive5/PROTOCOL.md), [selection](../qualification/m5-adaptive5/selection.json), [receipt](../qualification/m5-adaptive5/receipt.json), [verifier](../qualification/m5-adaptive5/verify_receipt.py).

## Matched fitting

Same frozen pretrained SmolLM2-135M BF16 source, 210 matrices, same activation second moments (training only, 1,024 targets per matrix), group64 and exact binary16 scale rounding. Fixed pentary {-2,-1,0,1,2} versus adaptive {-r,-1,0,1,r}, six predetermined ratio candidates, shared ratio per matrix. Matched INT4 uses same scale-search factors and refinement. This is conventional adaptive nonuniform quantization (related prior art MAE); no new training, neural fine-tuning or algorithmic novelty claim.

All 106,168,320 integer codes per arm physically encoded and exactly round-tripped, scale streams and adaptive ratio metadata written and hash-verified per matrix, all three same untouched BF16 tensors. Additional ratio sidecar 420 B (210 × 2 bytes). Each chosen ratio improves or matches fixed weighted SSE by construction.

| Format | Weighted diagonal SSE | Relative Frobenius error | Projected tensor bytes |
|---|---:|---:|---:|
| Fixed five | 247,910.77 | 30.332% | 91,529,856 |
| Adaptive five | 227,912.01 | 29.620% | 91,530,276 |
| Matched INT4 PTQ | 33,278.44 | 11.160% | 113,095,296 |

Weighted reconstruction SSE reduced **8.07%**. All 210 selected ratio >2: 150 at 2.5, 57 at 3, 3 at 4. This indicates wider outer levels under this reconstruction objective/grid for this model, not a universal ratio law. Matrix selection based solely on original calibration moments, not final quality. The same source code representation uses 19-byte group64 and one FP16 scale; no native kernel for adaptive ratios qualified.

## Heldout quality: six matched evaluation arms

128 fresh disjoint LAMBADA docs (all earlier 256 examples excluded), 10,339 scored next-token positions. Same corpus (not independent corpus); teacher-forced token top1, CPU dense FP32 dequantized execution. Prior QAT weights use qualified compact FP16 scales and dense19 byte accounting, not equal PTQ training budgets. All six evaluations passed integrity checks.

| Arm | Projected MB | PPL ↓ | Token top1 % ↑ |
|---|---:|---:|---:|
| Original BF16 source | 269.030 | 28.5423 | 36.0867 |
| Fixed five PTQ | 91.530 | 262.0230 | 16.1428 |
| Adaptive five PTQ | 91.530 (+420 B) | 180.9340 | 18.8123 |
| Matched INT4 PTQ | 113.095 | 36.9451 | 33.7944 |
| Prior fixed five QAT | 91.530 | 95.1775 | 22.4780 |
| Prior INT4 QAT | 113.095 | 34.6264 | 33.6880 |

**Adaptive benefit criterion PASS:** PPL ratio 0.69053 versus fixed five PTQ (30.95% reduction), paired 95% CI 0.62305–0.77203 (22.80–37.69% reduction); top1 +2.6695 pp, paired CI +1.8513..+3.4712 pp. Only 420 bytes more, so this demonstrates a meaningful conditional improvement in the five-level post-training regime.

**Near INT4 FAIL:** adaptive vs matched INT4 PTQ PPL ratio 4.897x, vs prior QAT INT4 5.225x. Prior fixed five QAT still substantially better than adaptive PTQ (PPL 95.18 vs 180.93); the adaptation did not replace learned code changes. No native throughput, generation quality, energy, resident-memory measurement or SOTA/product claim. Estimated tensor budget excludes complete container overhead. Peak evaluator RSS 1,161,308 KiB is not native model memory.

Decision: adapt the QAT procedure to nonuniform codebook levels in matched fixed/adaptive/INT4 arms, same train-token and optimizer budget and fresh heldout; compare against each arm's frozen initial checkpoint and prior best baseline. Keep ratio fixed for a first clean comparison; further learning of ratio optional only after a preregistered separate experiment. Stronger practical INT4 baseline remains necessary. No GPU or production runtime activation, master unchanged. Receipt SHA-256 d71f385394eb0fff181d92087267a4dc143f3ba4d58a3482aa884f4a8261fc89.

