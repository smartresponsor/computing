# M5 fixed-code scale distillation screen

**Completed, 3/3 matched training arms and 7/7 final evaluations.**
Real gradient adaptation of quantization scales recovers some
ternary/pentary quality, but the same schedule harms already stronger
INT4. No equal-quality advantage, full-weight QAT, or release claim.
Signed [preregistration](../qualification/m5-scale-distillation/PROTOCOL.md)
ada02dd2367809e85865fe7f4d78f2b8952593eb. Same SmolLM2-135M and exact
previously calibrated integer codes and FP64 scales. Every initial
packed and scale hash verified against the previous calibration
receipt. 210 matrices per variant, 106,168,320 frozen integer codes,
1,658,880 trainable log-scale multipliers; no other trainable weights
or float residual. Train split 16 fixed chunks separated from prior
calibration chunks, full-vocabulary frozen teacher log-probabilities,
1,024 target tokens and 16 AdamW steps per variant, identical budget.
Final effective scales checked finite/positive and within prescribed
bounds, zero groups canonical; fixed codes independently repacked
and all hashes reverified. No GPU.

Final evaluation on eight new non-overlapping 256-token windows
from the pinned WikiText-2 test corpus (distinct from all 16
windows measured earlier), 2,040 scored next tokens each. This
is a fresh window subset, not a completely new dataset. No test
window used in training or selection; final evaluation after
all three training arms frozen. Dense FP32 exact discrete-scale
reconstruction, with no speed or runtime memory inference.

| Representation | Initial PPL | Adapted PPL | Initial top-1 | Adapted top-1 | Projected tensor MB |
|---|---:|---:|---:|---:|---:|
| BF16 weights, FP32 reference | 27.280 | 27.280 | 40.29% | 40.29% | 269.030 |
| Ternary | 1,303,694 | 1,812.397 | 0.196% | 7.647% | 91.530 |
| Pentary | 359.857 | 160.083 | 17.206% | 21.324% | 106.460 |
| INT4 | 33.411 | 61.585 | 37.843% | 29.461% | 123.049 |

Ternary PPL improves ~719x but remains far from reference. Pentary
PPL improves 2.25x (ratio 0.445, descriptive paired 95% interval
0.195–0.772); top-1 +4.12 pp (interval -0.54 to +9.90 pp,
uncertain at this sample size). INT4 PPL worsens 1.843x
(interval 1.640–2.065), top-1 -8.38 pp. Compare pentary against
the **best tested INT4, the initial calibrated arm**: adapted
pentary still has 4.79x PPL (interval 4.10–5.73), -16.52 pp
top-1, for 13.48% lower projected tensor storage. The schedule
does not justify degrading INT4 to make the competitor appear
stronger. Top-1 is teacher-forced next-token accuracy, not QA
accuracy or general quality. Neither low-bit lane satisfies the
historical 1% quality bar.

Training process wall (loading/scale training/export, not initial
quantization or shared teacher preparation): 19.53 / 20.07 / 21.11 s,
peak RSS 2,044,372 / 2,047,940 / 2,045,744 KiB for ternary/pentary/
INT4. All 16 steps finite; independent receipt compares exact
initial/final file pins, code and scale digests, training trajectory
and held-out outcomes. Changed scales 1,658,879 / 1,658,879 /
1,658,878. Effective scale storage unchanged. We do not claim
full model retraining, deployment, measured native throughput,
energy, or equivalent-quality storage advantage.

[Full receipt](../qualification/m5-scale-distillation/receipt.json);
raw teacher targets, model, codes and learned scale tensors remain
on Gold, not in Git. Per-step loss is on varying training examples,
not a monotone convergence metric.

## Research decision

The fixed-code pilot establishes recoverability with modest CPU
training, but pentary still substantially trails calibrated INT4.
The next meaningful comparison is a separately preregistered
matched learning-rate/budget study and/or STE QAT that can change
discrete codes, including an INT4 control with its best calibrated
baseline retained. Use disjoint tuning and a genuinely fresh
final benchmark; do not repeatedly inspect this test subset or
select parameters on it. Full-weight QAT may need the server
resources; quantify training cost and equivalent-quality frontier
before any native kernel integration or GPU campaign. This receipt
authorizes neither new training nor production changes.
