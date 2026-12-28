# Frozen HellaSwag validation — independent local-training corpus

Complete: 36/36 CPU segments, nine frozen modes, 128 questions, 512 choices per mode, 3,787 correct-ending scored tokens per mode. No retraining, GPU, new runtime, or production activation. Preregistered source, dataset revision and frozen token receipt at `e32582afda9eec8d360129bf787b7a1839c48890`. [HellaSwag paper](https://aclanthology.org/P19-1472/), [pinned MIT dataset card](https://huggingface.co/datasets/Rowan/hellaswag/blob/218ec52e09a7e7462a5400043bb9a69a41d06b76/README.md). Independent of the local QAT training and LAMBADA holdouts, not necessarily of the original model pretraining. This is a deterministic subset and a transparent token-normalized local protocol, not an official full-benchmark leaderboard score.

| Mode | Gold continuation PPL | Gold token top1 | Raw answer accuracy | Token-normalized answer accuracy | Projected tensor bytes |
|---|---:|---:|---:|---:|---:|
| adaptive-48 | 40.1692 | 31.29% | 37/128 (28.91%) | 37/128 (28.91%) | 91,530,276 |
| adaptive-72 | 37.8163 | 30.95% | 39/128 (30.47%) | 41/128 (32.03%) | 91,530,276 |
| fixed-48 | 47.1058 | 27.33% | 39/128 (30.47%) | 42/128 (32.81%) | 91,529,856 |
| fixed-72 | 43.5717 | 29.76% | 38/128 (29.69%) | 39/128 (30.47%) | 91,529,856 |
| int4-24 | 15.9276 | 41.93% | 48/128 (37.50%) | 60/128 (46.88%) | 113,095,296 |
| int4-48 | 15.7335 | 42.12% | 44/128 (34.38%) | 57/128 (44.53%) | 113,095,296 |
| int4-72 | 15.7648 | 42.51% | 44/128 (34.38%) | 61/128 (47.66%) | 113,095,296 |
| prior-int4 | 15.5325 | 42.83% | 47/128 (36.72%) | 57/128 (44.53%) | 113,095,296 |
| reference | 13.6459 | 44.89% | 47/128 (36.72%) | 63/128 (49.22%) | 269,030,016 |

## Paired continuation comparisons: 72 vs 48

| Mode | PPL change | 95% CI | Normalized accuracy change | 95% CI | Joint gate |
|---|---:|---:|---:|---:|---|
| adaptive | -5.86% | [-7.45, -4.23]% | +3.12 pp | [-2.34, +8.59] pp | PASS |
| fixed | -7.50% | [-9.90, -5.05]% | -2.34 pp | [-7.03, +2.34] pp | FAIL |
| int4 | +0.20% | [-0.75, +1.16]% | +3.12 pp | [-0.78, +7.81] pp | FAIL |

Adaptive alone passes the preregistered joint gate (PPL improvement and no worse than 5 percentage points on normalized answer accuracy at the lower CI). It correctly selects 41/128 rather than 37/128 answers; the +3.125 pp point estimate is not a statistically established improvement (CI crosses zero). Fixed PPL improves but normalized choice accuracy noninferiority is not established. INT4 likelihood improvement is not established; answer point accuracy rises. Adaptive72 versus fixed72 PPL is 13.21% lower (CI 9.23–16.87%); normalized answer gain +1.56 pp remains inconclusive. Relative adaptive/INT4 likelihood gap narrows 6.04% (95% CI 4.18–7.87%), but the change in normalized accuracy gap is zero (CI −7.03..+7.03 pp).

All four near-INT4 gates fail. Adaptive72 PPL 37.82 versus best INT4 PPL 15.53 (2.435×; CI 2.306–2.579), and 32.03% normalized answer accuracy versus best INT4 accuracy 47.66%. This independently supports a direction of likelihood recovery, not parity or consumer-quality superiority. The 19.07% projected packed tensor-byte saving remains, not a measurement of installed model size, memory residency, latency or energy. The 128-document paired sample yields broad accuracy intervals, and a full benchmark and other tasks would be needed for claims of robust generalization. No causal claim about reduced learning rate without a constant-LR matched arm. Do not tune weights on this frozen holdout.

Research decision: incremental pure pentary training is recovering likelihood but remains far from useful INT4 quality; consider calibration-only mixed allocation using the improved frozen weights to seek a better size-quality frontier, with new holdout and a strong INT4 comparator. Retain negative results.

[Protocol](../qualification/m5-external-hellaswag/PROTOCOL.md), [sample receipt](../qualification/m5-external-hellaswag/samples-receipt.json), [receipt](../qualification/m5-external-hellaswag/receipt.json), [verifier](../qualification/m5-external-hellaswag/verify_receipt.py).
