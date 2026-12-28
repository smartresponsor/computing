# M5 — Fixed-code, scale-only quantization-aware distillation

Owner GO 2026-12-28 UTC. CPU-only bounded first training pilot after
the matched activation calibration screen a1717e4b147ce49968ff09af3a2a00fbc65397d7.
Question: can a small, identical distillation budget improve
low-bit model quality without raising representational storage?
This is actual gradient adaptation of per-group scales, **not**
full-weight STE/QAT, not natively low-bit pretraining, not native
inference acceleration. Keep discrete codes, embedding/head/norm
weights frozen; only 1,658,880 positive group scales are learned.

Same previously pinned SmolLM2-135M weights, tokenizer, CPU engine and
dependency lock. Regenerate exact activation-calibrated initial
ternary, pentary and signed INT4 codes/scales with the prior frozen
teacher second moments, 210 matrices. Verify every packed digest and
FP64 scale digest against the prior qualified receipt. Do not tune
initialization. Exact low-bit alphabet and group64 unchanged.

Distillation train rows: 16 disjoint 64-row chunks at odd indices of
33 evenly spaced train-row starts, excluding prior eight calibration
row chunks. Tokenize each chunk with the same tokenizer (no BOS),
take first 65 tokens; 64 scored next positions per step. Exactly 16
steps/1,024 target tokens per alphabet. The original FP32 teacher
log-probabilities at these positions are frozen and hashed before
training; no evaluation corpus used in training. Full-vocabulary
teacher KL (temperature 1) and true next-token CE objective
0.75 KL + 0.25 CE. Same order, no stochastic sampling, no early
stopping or hyperparameter change based on quality. Train FP32
log multipliers initially zero; AdamW lr 0.02, betas .9/.999,
eps 1e-8, weight_decay 0, clip global grad norm 1, clamp log
multipliers [-0.5,0.5]. All-zero groups get zero update and retain
scale 1.0. Store effective scales in FP64; final deployable integer
code × learned positive scale reconstructed in FP32 and evaluated,
not a float residual or extra runtime parameter. Dense simulation
during differentiation multiplies already dequantized FP32 weights
by exp(log multiplier); final exact discrete-scale reconstruction
may differ by last-bit FP32 rounding from the differentiable
training expression. No code changes/updates, no LoRA residual.

Fresh final windows: same pinned WikiText-2 raw *test split*, but
eight new disjoint 256-token windows at midpoint of gaps between
prior test screen windows (gap indices 0,2,...14). Assert no overlap
with the previous 16 test windows; train split distinct; validation
split used in preceding screen, not used here. This is a fresh
window subset, not an entirely new corpus. Freeze training and all
scales before any final evaluation. Score 255 next positions/window,
2,040 total, identical for FP32 teacher, original calibrated arms
and adapted arms; no BOS/cache. Primary PPL, secondary top-1,
paired percentile bootstrap 10,000 resamples, seed 20261228 over
8 windows. All results reported regardless of direction.
Report training wall time/RSS, gradient norms, losses, scale change
statistics, exact code hash, scale hash and unchanged storage.
No equivalent-quality, speed, energy, or 1% acceptance claim.
Bound each stage to 120 seconds per tool call; stop if crash,
non-finite, budget or memory issue; never raise resource limits.
