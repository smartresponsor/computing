# M5 — exact per-matrix allocation at common FP16 scale precision

Preregistered commit 2767ab85854ce44b3a343bd28d957f44da9eb7cd. Frozen selection signed and remotely verified before held-out evaluation: df372ae43841df5982001b1d1a78ddd9d990c5d5; SHA-256 2909016eaffd4efbc823a3df94de085835df07916211f043f745047c44ad630b.

[Protocol](../qualification/m5-matrix-allocation/PROTOCOL.md), [frozen selection](../qualification/m5-matrix-allocation/selection.json), [receipt](../qualification/m5-matrix-allocation/receipt.json), [offline independent DP/metric verifier](../qualification/m5-matrix-allocation/verify_receipt.py).

## Execution and selection

210/210 matrix substitutions on the frozen INT4 baseline, from physical packed-code / binary16 scale streams qualified in the prior screen, checked stream and matrix SHA-256, exact reconstructed numerical weights. Seven batches of 30, seven identical restored baseline checks. Four disjoint WikiText-2 train windows (starts 91, 12095, 24466, 36562) / 508 scored tuning tokens. 48/210 single-matrix substitutions decrease tuning NLL; this does not imply out-of-sample improvement or independence of effects. Exact integer-budget DP optimizes additive delta-NLL proxy; only frozen assignments evaluated. Independent receipt verifier reproduces all four selections via a different descending-budget recurrence.

Smallest 32-unit combination selects 18 attention projection matrices (6 V, 5 K, 4 Q, 3 O), no MLP. This is a bounded observation under small tuning set, not evidence that all attention is intrinsically robust. Larger budgets select 33, 63, 104 of 210 matrices.

## Held-out results

8/8 CPU evaluations; same 128 LAMBADA examples/10,384 scored next-token positions (disjoint from both earlier 64-document screens), original model weights unchanged, FP32 dequantized scoring. Same corpus, not independent corpus. No GPU or training. All sizes are projected tensor payloads including unchanged BF16 tensors, not runtime memory or complete container size.

| Arm | Pentary matrices | Projected MB | PPL | Token top1 % | Near INT4 |
|---|---:|---:|---:|---:|---|
| Original | — | 269.030 | 25.5048 | 37.3555 | — |
| INT4 | 0 | 113.095 | 30.6398 | 35.0443 | control |
| Matrix32 | 18 | 112.542 | 31.5666 | 34.6976 | **PASS** |
| Matrix96 | 33 | 111.436 | 33.0219 | 34.0716 | FAIL |
| Block96 | 21 | 111.436 | 32.9581 | 34.0235 | FAIL |
| Matrix240 | 63 | 108.948 | 36.6561 | 33.0701 | FAIL |
| Matrix480 | 104 | 104.801 | 43.6087 | 30.9900 | FAIL |
| Block480 | 105 | 104.801 | 44.1706 | 30.2099 | FAIL |

**First preregistered near-INT4 pass:** matrix32 saves 552,960 bytes / 0.489% vs compact INT4; PPL ratio 1.03025, paired 95% CI 1.02224–1.03833 (upper <1.05). Top1 delta -0.003467, CI -0.007731 to +0.000772 (lower >-0.01). Small but reproducible conditional storage/quality tradeoff, not equal quality, not commercial advantage and not comparison to practical GPTQ/AWQ. Other mixed budgets fail.

**Matched byte-level controls:** matrix96 vs block96 PPL ratio 1.00194 (CI 0.98967–1.01415); top1 +0.048 pp. Matrix480 vs block480 PPL ratio 0.98728 (CI 0.97168–1.00324), top1 +0.780 pp (CI +0.193..+1.397 pp). Neither meets preregistered joint matrix-benefit criterion (upper PPL CI <1). Larger allocation has directionally lower PPL and independently positive top1 interval, but no statistically established joint benefit. All comparisons preserve identical byte budgets. The additive small-sample proxy can overfit and miss cross-matrix interactions; do not retune on this evaluation.

Peak evaluator RSS 1,152,036 KiB, not native runtime memory. Receipt SHA-256 a957f71d11eb631a448dd6c20d29f1750046604470ee96a2d22231367abe1b88.

Decision: do not claim that small matrix selection solves the competitive problem. The next decision-focused question is whether better codebook fitting / compact packing and stronger matched practical INT4 controls improve the Pareto frontier. A compact payload with identical code values is worth testing independently of learning; stronger training budget and multiple seeds must be evaluated before broader claims. Preserve these negative findings; no runtime activation or master merge.

