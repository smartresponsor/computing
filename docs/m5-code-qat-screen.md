# M5 code-changing QAT — V3 segmented, fresh TinyStories evaluation

**18/18 training segments, 72/72 optimizer steps and 10/10 evaluation
arms complete.** All three representations improve over their
calibrated initial baseline. Pentary retains storage advantage
but still substantially trails INT4 quality.

[Preregistered protocol](../qualification/m5-code-qat/PROTOCOL.md),
c29b480546758a73b764ff0792b9f418a91b017c. Historical V1 stopped at
4,758,724 KiB RSS; V2 returned a transport timeout without metrics.
[Recomputed STE and segmented continuation](../qualification/m5-code-qat/V2_TIMEOUT_V3_SEGMENTED.md)
4b1d5ffc98c9063c36382a40afe1d0e85e933b90. Owner GO for V3; same
learning rule, training steps, frozen teacher and memory cap.
All saved checkpoint/optimizer-state chains independently
hash-verified. No extra optimizer steps or retry after errors.
24 steps/1,536 train target positions per alphabet; 2,442,240
rank8 low-rank parameters and 1,658,880 scale multipliers trainable
in each arm. All other weights frozen. Final checkpoints contain
integer code and FP64 scale tensors only, no residual adapters.
106,168,320 quantized weights in 210 matrices per alphabet;
independently verified every packed roundtrip and change count.

## New corpus

[TinyStories validation](https://huggingface.co/datasets/roneneldan/TinyStories/blob/f54c09fd23315a6f9c86f9dc80f725de7d8f9c64/TinyStories-valid.txt)
(CDLA-Sharing-1.0; digest pinned), previously unused dataset in
this experiment (model pretraining overlap unknown). Eight
disjoint windows, 2,040 scored tokens per arm; all training
completed before evaluation. Train and prior calibration used
separate chunks of WikiText-2 train, not TinyStories.
Top-1 is teacher-forced next-token accuracy, not QA or
conversation quality. Perplexity lower better.

| Representation | Initial PPL/top-1 | Prior scale-only PPL/top-1 | Code-QAT PPL/top-1 | Projected tensor MB |
|---|---:|---:|---:|---:|
| Original BF16/FP32 | 7.787 / 50.00% | — | — | 269.030 |
| Ternary | 15,519,009 / 0.00% | 1,652.604 / 2.94% | 380.234 / 15.29% | 91.530 |
| Pentary | 65.862 / 27.01% | 71.305 / 25.05% | 32.873 / 30.74% | 106.460 |
| INT4 | 9.648 / 46.42% | 14.990 / 40.69% | 9.072 / 47.84% | 123.049 |

All three improve versus initial. Pentary PPL ratio 0.499
(paired descriptive 95% interval 0.442–0.559); top-1 +3.73
percentage points (+1.96 to +5.49). INT4 also improves, so compare
against INT4 QAT (best tested), not the weaker INT4 scale-only:
pentary still has 3.62x PPL (3.42–3.87) and -17.11 pp top-1
(-19.56 to -14.85), with 13.48% less projected stored tensor
payload. Across corpora raw scores are not directly comparable;
TinyStories text is a different, easier domain. Scale-only
pentary even falls below initial on this new corpus; this is
why fresh held-out validation matters. No lane passes historical
1% equivalent-quality product gate.

## Training cost and resource qualification

| Alphabet | Changed integer codes | Segmented process wall s | Peak RSS KiB |
|---|---:|---:|---:|
| Ternary | 726,025 | 238.75 | 1,504,444 |
| Pentary | 752,990 | 255.38 | 1,496,144 |
| INT4 | 745,825 | 279.55 | 1,702,844 |

Total 2,224,840 actual changed codes. Cost includes six process
reinitializations and checkpointing per arm, not shared teacher
preparation or final evaluation. All under original 3,600,000
KiB cap; no timeout, no GPU, no system runtime changes. This
qualifies bounded code-changing CPU QAT with checkpoint/resume
on Gold. Not a runtime model memory/speed/energy measurement.
Expected packed payload unchanged, no persisted LoRA residual.

[Hash-only full receipt](../qualification/m5-code-qat/v3-receipt.json)
contains all 18 segment receipt/checkpoint/log digests, teacher
pins, per-matrix packed and scale digests, final raw evaluation
hashes, training statistics and paired intervals. Local protected
model and corpus artifacts, checkpoints and actual tensor values
are not redistributed. No production graph change.

## Decision

Code-changing adaptation is materially useful as research, and the
recomputed training mechanism is now actually demonstrated. Pentary
is not yet a competitive equal-quality replacement for INT4. A
next bounded experiment could test learning-budget curves and/or
mixed precision for sensitive layers with explicit storage budgets;
keep the best calibrated/QAT INT4 control, disjoint tuning and a
fresh final benchmark. Full-model QAT and longer training may need
server resources. Avoid repeatedly optimizing on TinyStories or
claiming extrapolation from 2,040 tokens. No automatic new
training or GPU authorization follows.
