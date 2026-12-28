# M5 activation-aware calibration screen (exploratory, CPU-only)

Owner GO 2026-12-28 UTC. Follow-up to matched naive quality screen
091ae025f11f6d1c8a8951214002994d70a88513. Question: can inexpensive
activation-aware post-training calibration (not QAT or retraining)
restore quality and establish a reason to invest in low-bit adaptation?

Reuse the exact Apache-2.0 SmolLM2-135M model, tokenizer, CPU FP32
engine and verified dependency lock from the earlier preregistration.
Freeze weights outside the same 210 linear matrices. Dataset
Salesforce WikiText-2 raw, exact same pinned revision, train and
validation splits with separate digests (data-pins.json); prior test
split is NOT accessed for this experiment. License as in prior
protocol, local corpus only. Never publish text, weights or activations.

Calibration: original FP32 teacher, eight fixed 128-token windows from
separate evenly spaced 64-row chunks of the train split. Collect
per-input-channel FP64 mean square activation for each named linear
module using a forward pre-hook. Exactly 1,024 calibration tokens
per module, no labels, no gradient, no model changes during
collection. Freeze the resulting 210 channel arrays before evaluation.

Seven arms: FP32 reference; for each alphabet, unweighted and
activation-weighted MSE scale selection:
ternary [-1,1], pentary [-2,2], signed INT4 [-8,7]. INT4 is an
ordinary symmetric-zero-point signed nibble comparator, not a
claim to match state of the art. Same group64, same weight-only
candidate grid [1,.875,.75,.625,.5,.375,.25] times group max
positive/high or absolute negative/abs(low), whichever is greater.
All-zero groups use scale 1.0. Input-channel weighted SSE uses
mean-square divided by the layer-wide channel mean plus a floor
1e-6 (mean zero -> all ones); unweighted SSE is identical with ones.
For each group, one additional analytic fixed-code scale update
s=sum(weight*q*w)/sum(weight*q*q); positive only, clipped to range
[0.125*absmax_scale,absmax_scale], requantize, accept only strictly
lower same-objective SSE. Same computation budget for all six
low-bit arms. Tie larger original grid scale, and no accept on
refinement tie. P12 nearest ties away from zero, f64 scale and
objective. No adaptation based on validation. Verify all exact
base3 (5/byte), base5 (3/byte), or nibble (2/byte) roundtrips,
zero tails, f64 scales, actual tensor payload estimates.

Fresh evaluation: eight disjoint 256-token windows evenly spaced
across tokenized validation, no BOS; 2,040 next tokens per arm;
same FP32 eager model, four threads, deterministic, no cache.
Primary perplexity, secondary top-1 prediction accuracy; paired
10,000-replicate percentile bootstrap (seed 20261228) over windows
for reference-relative ratios and each weighted/unweighted delta.
Exploratory small sample, no formal 1% product-quality qualification.
Time and RSS are dense simulation only; no native speed, trained
model, equal-quality memory or energy claim. If calibration fails,
stop this approach and consider matched-budget QAT with adequate
training resources, disjoint final evaluation and an INT4 comparator.
No automatic further calibration, QAT or GPU.
