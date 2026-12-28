# Matched QAT continuation 48→72: lower learning rate

Status: completed bounded CPU research; production and GPU not activated. Preregistration `60b6e7c645075df4ddec8f1714bb2059e61457f9`; frozen selection `861c83dd4338bb04dfb8df91148705a3bdc5bd89`. New teacher windows disjoint from all previous windows; 72/72 additional optimizer steps, 18/18 segments, 9/9 evaluations. Preserved AdamW moments and counters; same 4,101,120 trainable parameters, frozen codebook ratios, clipping, KL/CE loss. Halved learning rates for all arms. 128 previously unused LAMBADA documents, 10,256 scored tokens. Identical documents/tokens for nine modes. Lower perplexity is better; top1 is token-level teacher-forced accuracy, not task-level accuracy.

| Mode | Perplexity | Top1 | Projected tensor bytes |
|---|---:|---:|---:|
| reference | 26.5385 | 37.520% | 269,030,016 |
| fixed-48 | 91.6904 | 23.576% | 91,529,856 |
| fixed-72 | 83.9708 | 24.678% | 91,529,856 |
| adaptive-48 | 77.5902 | 25.936% | 91,530,276 |
| adaptive-72 | 74.1777 | 26.229% | 91,530,276 |
| int4-48 | 33.9311 | 35.043% | 113,095,296 |
| int4-72 | 33.1620 | 34.867% | 113,095,296 |
| int4-24 | 33.3220 | 34.633% | 113,095,296 |
| prior-int4 | 32.2276 | 35.023% | 113,095,296 |

## Paired improvements (72 vs 48)

10,000 document-paired bootstrap replicates (95% percentile intervals). Preregistered gates require upper PPL ratio < 1 and lower top1 delta ≥ −1 pp.

| Arm | PPL change | 95% CI | Top1 change | 95% CI | Gate |
|---|---:|---:|---:|---:|---|
| adaptive | -4.40% | [-5.46, -3.34]% | +0.293 pp | [-0.213, +0.791] pp | PASS |
| fixed | -8.42% | [-10.02, -6.78]% | +1.102 pp | [+0.563, +1.647] pp | PASS |
| int4 | -2.27% | [-2.90, -1.61]% | -0.176 pp | [-0.534, +0.184] pp | PASS |

Adaptive-to-INT4 relative PPL gap narrowed 2.18% (95% CI 0.98–3.38%; gate PASS). Adaptive72 vs fixed72 is 11.66% lower PPL. Projected tensor footprint is 19.07% below INT4; still not near INT4: relative PPL 2.302× strongest measured prior INT4, top1 -8.795 pp. All four near-INT4 gates FAIL.

The continuation improves all three arms relative to their frozen step-48 versions. Fixed gains more here; adaptive remains better than fixed. The adaptive gap narrowing is smaller than in the earlier 24→48 campaign, but the holdout and training windows differ; do not infer a precise convergence rate or causal effect of reducing LR (no matched constant-LR arm). A useful next experiment is a frozen independent corpus/task evaluation before additional tuning, and a matched constant-LR control if the LR question is pursued. Repeated LAMBADA splits do not constitute independent external validation. No native inference throughput, RSS benefit, energy, product superiority, or literature priority claim. Tensor-byte calculations are projected packing, not measured model residency.

Artifacts: [protocol](../qualification/m5-qat-lower-lr/PROTOCOL.md), [receipt](../qualification/m5-qat-lower-lr/receipt.json), [verifier](../qualification/m5-qat-lower-lr/verify_receipt.py). Raw teacher, checkpoints, exports and per-document evidence stay outside Git; evidence-index records custody.
