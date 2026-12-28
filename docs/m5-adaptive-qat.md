# M5 — matched QAT on adaptive pentary codebooks and compact scales

Preregistered 62ea2dea2b1a2a530b14cc2581b2f634b5befdf2. [Protocol](../qualification/m5-adaptive-qat/PROTOCOL.md), [training/gradient fixtures](../qualification/m5-adaptive-qat/train.py), [frozen selection](../qualification/m5-adaptive-qat/trained-selection.json), [receipt](../qualification/m5-adaptive-qat/receipt.json), [offline independent receipt verifier](../qualification/m5-adaptive-qat/verify_receipt.py). All three arm weights and 18 segment chains signed and pushed before heldout scoring: fb9bc9336e45469ceb2a3e01eb6a5207dc2bc83b, trained-selection SHA-256 5372f748761158db74bccb8e02bfa7fb9f6b0b6a35549195110d2328f2bb9a5d.

## Matched execution

Same original SmolLM2-135M, frozen compact PTQ initial codes/FP16 scales (prior adaptive5 screen), unchanged BF16 embeddings/head/norms. Adaptive outer ratio per matrix remained fixed; 420-byte FP16 ratio sidecar. Recomputed STE forward and gradients tested against explicit surrogate for fixed, adaptive r2.5/3/4, and INT4, exact export, independent deterministic AdamW resume fixture. Frozen initial latent corrected by at most one float32 ULP when needed to assert exact starting codes. Both fixed and adaptive use compact 19-byte group64 packed code stream; signed INT4 32 bytes. Scale rounding in forward is binary16 for all arms with STE; no residual adapter.

24 train steps / 1,536 next-token targets per arm, same exact prior V3 WikiText train teacher and ordering, rank8 A/B and scale training budget, same AdamW, global gradient clip and logmul bound. 72/72 steps, 18/18 segments and optimizer checkpoint chains verified, no nonfinite or model failures. One transport connection failure before fixed step4 confirmed no process, log or checkpoint, retried without duplicate training. All 210 matrices in each arm (318,504,960 exact integer codes total) exported plus physical binary16 scales, per-matrix SHA roundtrip. Unchanged ratio sidecar verified readback. Peak training RSS is evaluator/trainer memory only, not native model memory.

| Arm | Changed codes | Mean training objective | Peak RSS KiB | Summed segment wall seconds |
|---|---:|---:|---:|---:|
| Fixed five | 793,020 | 2.45699 | 1,574,924 | 298.13 |
| Adaptive five | 654,686 | 2.31378 | 1,919,212 | 310.46 |
| INT4 | 799,082 | 1.23033 | 1,801,028 | 310.35 |

Execution times include reload/checkpoint overhead, not inference throughput or hardware comparison. No live GPU or runtime activation.

## Fresh disjoint heldout

9/9 evaluations of 128 fresh LAMBADA documents (excluded all prior 384 scored docs), 10,154 scored next-token positions, identical token hash, same corpus not independent dataset. Unknown pretraining overlap. CPU FP32 dense dequantized teacher-forced next-token metrics, not generation quality. Prior QAT controls use exact qualified compact scale/packing, different prior initialization; not the same matched new training budget.

| Arm | Projected MB | PPL ↓ | Token top1 % ↑ |
|---|---:|---:|---:|
| Original reference | 269.030 | 27.4483 | 36.6851 |
| Fixed five initial | 91.530 | 238.3970 | 16.8308 |
| Adaptive five initial | 91.530 (+420 B) | 173.3040 | 18.6921 |
| INT4 initial | 113.095 | 35.9069 | 33.7404 |
| Fixed five final | 91.530 | 95.8207 | 22.5625 |
| Adaptive five final | 91.530 (+420 B) | 89.2606 | 23.7837 |
| INT4 final | 113.095 | 34.8842 | 33.6222 |
| Previous fixed five QAT | 91.530 | 91.6382 | 22.7890 |
| Previous INT4 QAT | 113.095 | 33.3854 | 34.0162 |

**Adaptive QAT benefit PASS** against matched fixed-QAT: PPL ratio 0.93154 (−6.85%; paired 95% CI 0.90512–0.95793, −9.49..−4.21%), top1 +1.2212 pp (CI +0.548..+1.909 pp), with only 420 bytes extra. Adaptive initial to final PPL −48.49% and token top1 +5.09 pp. Fixed initial to final PPL −59.81% and top1 +5.73 pp; INT4 initial to final PPL −2.85%, top1 change −0.12 pp (CI crosses 0). Adaptive final vs previous fixed pentary QAT PPL −2.59% (CI −5.55..+0.45%; superiority not established for PPL), top1 +0.995 pp (CI +0.316..+1.698 pp). All metrics and comparisons preserved.

**Near-INT4 FAIL against all three INT4 controls.** Against strongest measured prior INT4: adaptive PPL 2.674x (95% CI 2.559–2.793), top1 −10.23 pp. The adaptive final saves 21,565,020 projected bytes (19.068%) versus compact INT4, but quality is substantially worse. This supports a bounded improvement in the five-level regime, not competitive superiority at equal quality. 24 steps / 1,536 targets is a very small adaptation budget, measured on one model/seed/corpus; no optimized GPTQ/AWQ, native whole-model inference, speed/energy/residency, SOTA or product-readiness claims.

Next decision-focused experiment: matched learning curve with new disjoint teacher targets and longer optimizer continuation from saved checkpoints, at explicit equal budgets and a fresh heldout set, while keeping the strongest INT4 reference; determine whether the gap falls sufficiently rather than extending allocation micro-pilots. No additional training authorized by this result itself. Receipt SHA-256 a184788ff3b78a5faa3e1912da5a280a9cddcfbde0d9a19d5763de06e575ef7e.

