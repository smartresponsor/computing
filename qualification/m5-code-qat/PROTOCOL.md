# M5 code-changing, low-rank QAT/distillation screen

Owner GO 2026-12-28 UTC. Prior scale-only distillation
ded7a21059fb7dec29d696b296e9e47f54d337a0 recovered some quality;
strongest calibrated INT4 remains best. Low-rank-assisted QAT with
STE, not full unconstrained weight training or native inference.

Same exact SmolLM2-135M, prior activation-calibrated code/scale
initialization, 210 matrices, group64, ternary [-1,1], pentary
[-2,2], signed INT4 [-8,7]. Frozen original weights divided by
calibrated group scale in FP64 then cast FP32 form latent base.
If FP32 conversion creates rounding discrepancy, move affected
values one ULP toward correct q and assert exact prior codes.
Train rank8 A/B (A uniform +/-1/sqrt(input width), seed 20261228,
B zero), plus per-group log-scale multipliers initially zero.
Code = nearest-ties-away(latent+B@A) saturated. Forward exact q
times positive FP64 scale cast FP32, with clipped STE gradient
within [lo-0.5,hi+0.5] plus scale gradient. Export discrete codes
and FP64 scales only, no float residual or extra parameters.
Unchanged embedding/head/norms frozen. Record actual changed codes
and exact packed roundtrip.

Training: pinned WikiText-2 raw train, 24 disjoint 64-row chunks
from 101 evenly spaced candidates, exclude starts within 64 rows
of prior eight calibration and 16 scale-only chunks, then 24
evenly spaced eligible starts. First 65 tokens/chunk (no BOS),
1,536 scored targets, 24 steps per arm. Frozen full teacher
log-probs, KL temperature 1 weight .75 + truth CE .25, same order.
AdamW lr .01 A/B and .005 scales, betas .9/.999, eps 1e-8,
weight decay 0, global gradient clip 1, log scale clip +/-0.5.
No validation tuning, same training capacity and budget for all.
All-zero final groups canonical scale 1.

Fresh independent corpus: [TinyStories validation](https://huggingface.co/datasets/roneneldan/TinyStories/blob/f54c09fd23315a6f9c86f9dc80f725de7d8f9c64/TinyStories-valid.txt),
CDLA-Sharing-1.0, synthetic short stories, different from WikiText;
pretraining overlap unknown. Pinned digest in eval-pins.json.
Split by literal <|endoftext|>, eight evenly spaced nonoverlapping
eight-story chunks, first 256 tokens each, no BOS; 2,040 targets,
context reset. Freeze all training before evaluation. Ten arms:
FP32 reference, three calibrated initial, three prior scale-only,
three code-QAT. Keep best INT4 comparator. PPL and top-1, paired
descriptive bootstrap over eight windows, 10,000 seed 20261228.
No product/quality equivalence or speed/RSS/energy inference from
dense FP32 simulation. No GPU. Stop at first non-finite, RSS
>3.6 GB at step boundaries or 120s stage timeout; no automatic retry,
extension, or deployment. No text, weight, teacher output
redistribution.
