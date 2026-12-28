# M5 mixed pentary/INT4 precision — block sensitivity

**30/30 sensitivity ablations, 9/9 final evaluation arms complete.
Sensitivity ranking helps at equal storage; no tested mixed arm
meets the preregistered exploratory near-INT4 quality bar.**

[Signed preregistration](../qualification/m5-mixed-precision/PROTOCOL.md)
93935b96740d53d3e8f14030f7419af9e4043429.
Same exact QAT V3 trained pentary and INT4 codes/scales; no new
training, no float residual, unchanged embedding/head/norms.
On separate WikiText-2 train chunks (1,016 scored positions), swap
one complete seven-matrix layer at a time from INT4 to pentary,
record full-model NLL change, restore original INT4 weights.
Ranked low to high sensitivity, all layers save 552,960 projected
bytes. Full baseline restored exactly after each ten-layer batch.
The frozen [selection](../qualification/m5-mixed-precision/selection.json)
signed/pushed before held-out evaluation at
ee63e45f044ea6e66ca212d0539d1d346ad6d9f8.
Layer rank begins 6, 7, 12, 2, 17, 27; most sensitive 29, 0, 1,
11, 28, 24 (zero-indexed).

## Held-out result

New [LAMBADA OpenAI English test](https://huggingface.co/datasets/EleutherAI/lambada_openai/blob/900124bf3b8235c6daf21033af9948b3f07346c4/data/lambada_test_en.jsonl)
(MIT metadata; card references modified MIT; no corpus redistribution),
64 preregistered evenly spaced narratives, 5,173 scored next
tokens, not WikiText or TinyStories. Pretraining overlap unknown.
Identical contexts/tokenizer for every arm, dense CPU FP32.
Primary PPL over all next positions, secondary exact next-token
top-1 and teacher-forced last word token suffix exact fraction
(not standard greedy multi-token LAMBADA accuracy).

| Precision assignment | Pentary layers | Projected tensor MB | PPL | Token top-1 | Suffix exact |
|---|---:|---:|---:|---:|---:|
| Original BF16 weights, FP32 | — | 269.030 | 27.757 | 36.17% | 43.75% |
| QAT INT4 | 0 | 123.049 | 33.490 | 34.14% | 42.19% |
| Ranked | 3 | 121.390 | 35.816 | 33.29% | 39.06% |
| Ranked | 8 | 118.625 | 39.733 | 31.65% | 32.81% |
| Ranked | 15 | 114.754 | 47.239 | 29.42% | 18.75% |
| Ranked | 22 | 110.883 | 57.567 | 27.88% | 7.81% |
| All pentary QAT | 30 | 106.460 | 92.940 | 22.83% | 3.13% |
| Uniform control | 15 | 114.754 | 54.815 | 27.72% | 18.75% |
| Worst-ranked control | 15 | 114.754 | 62.038 | 26.75% | 9.38% |

At identical 15 pentary layers / 114.754 MB, ranking reduces
PPL by 13.82% vs uniform (paired bootstrap PPL ratio
0.862, 95% descriptive interval 0.833–0.892), 23.86% vs
worst-ranked (ratio 0.761, interval 0.728–0.796). This
validates the sensitivity ranking on a separate corpus,
not quality equivalence to full INT4.

Closest tested mixed candidate, 3 pentary layers, saves just
1.35% stored tensor payload; PPL ratio 1.0694 (interval
1.0557–1.0836), top-1 -0.851 percentage points. It fails even the
less stringent preregistered near-INT4 screen (upper PPL ratio
<=1.05 and lower top-1 difference >=-0.01).
No mixed arm passes. Ranked15 saves 6.74% but PPL worsens
41.05% vs INT4; ranked30 saves 13.48% but PPL worsens 177.51%.
Do not substitute an inferior model to claim a memory win.

Storage projections retain the same group64 FP64 scales and
unchanged BF16 tensors; not a comparison to best practical
INT4 implementations with more compact scale metadata. No
inference speed/RSS/power or whole-model product acceptance
claim. [Full hash-only receipt](../qualification/m5-mixed-precision/receipt.json)
contains frozen source/model/selection pins, window scores,
all paired bootstrap intervals and storage estimates.
No weights, data or model outputs redistributed.

## Decision

The meaningful result is cross-corpus sensitivity ranking at fixed
storage and a measured quality/storage frontier, which prevents
wasting time on indiscriminate all-pentary conversion. Whole-block
mixing alone is insufficient for near-INT4 quality on this model.
Consider finer matrix/group-granularity allocation with a
preregistered budget, compact scale metadata (same rules for all
formats), and stronger ordinary INT4 comparator; any further
tuning needs disjoint data and a new final benchmark. Alternatively
invest in training quality or stop this low-bit shape. No automatic
new training, GPU campaign or production change.
