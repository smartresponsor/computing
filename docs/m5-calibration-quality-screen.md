# M5 activation-aware calibration: ternary, pentary, INT4

**Seven arms complete; pentary substantially recovers, but INT4
remains much better quality. No equal-quality product win.**
Signed preregistration e2913e8fbea213275366f714c2569260663ae8df,
[protocol](../qualification/m5-calibration-screen/PROTOCOL.md).
Same pinned SmolLM2-135M as the prior naive PTQ experiment.
Fresh WikiText-2 validation, not the previously measured test corpus,
2,040 scored next tokens per arm. Separate train split: 1,024 actual
teacher activation tokens per each of 210 matrices; frozen diagonal
second moments, no labels, gradients or retraining. Same 64-weight
groups, grid and one fixed-code analytic scale update for all six
low-bit arms. Plain signed INT4 comparator, not optimized AWQ/GPTQ.
All 106,168,320 discrete weights per candidate verified lossless
packing roundtrip. Only weight conversion varied; dense CPU FP32.

| Representation | Unweighted PPL | Calibrated PPL | Unweighted top-1 | Calibrated top-1 | Projected tensor MB |
|---|---:|---:|---:|---:|---:|
| Original BF16/FP32 execution | 26.269 | 26.269 | 38.82% | 38.82% | 269.030 |
| Ternary | 11,038,739 | 1,845,217 | 0.147% | 0.245% | 91.530 |
| Pentary | 35,037 | 241.725 | 2.745% | 20.147% | 106.460 |
| INT4 | 38.571 | 31.774 | 35.588% | 36.520% | 123.049 |

Lower perplexity is better. Top-1 is exact teacher-forced next-token
prediction, not task accuracy or conversation quality. Calibration
improves pentary perplexity by ~145x and top-1 by 17.40 percentage
points (descriptive paired bootstrap 13.73–20.83 pp). Pentary still
has 9.20x the original perplexity and 7.61x calibrated INT4
(95% descriptive interval 6.93–8.37); the top-1 gap vs INT4 is
16.37 pp. Ternary remains catastrophic, and its relative PPL
improvement is uncertain at this small sample. INT4 PPL is still
20.96% above the original reference (descriptive interval +16.31%
to +25.98%). No method qualifies the historical 1% quality bar.

Projected storage including scales and fixed embeddings/norms:
pentary is 13.48% smaller than INT4 (106.46 vs 123.05 MB),
but **not at equivalent quality**. Same group size and 64-bit
scales for all candidates; no runtime memory, speed or energy
comparison inferred from dense simulation. Actual learned weight
adaptation is not performed. Separate model/activation/data
assets remain local. [Hash-only receipt](../qualification/m5-calibration-screen/receipt.json)
contains checksums, per-matrix metrics, per-window loss and
bootstrap intervals. No GPU or production change.

## Research decision

A small amount of distribution-aware calibration materially helps
pentary without gradient training; it establishes a better candidate
than naive conversion, not consumer value. Ternary and pentary
remain unqualified. The next informative experiment is a
matched-budget QAT/distillation pilot on the same parent: preserve
the discrete alphabet and compare to INT4 quality/size using a
fresh final held-out corpus. Avoid assuming additional training
will close the gap; report training cost and validation trajectory.
Do not substitute production graph or restart GPU data-plane
qualification. Server CPU measurements remain separate. No new
training authorization is implied by this receipt.
