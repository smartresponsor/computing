# M5 mixed precision — pentary/INT4 block sensitivity

Owner GO 2026-12-28 UTC. No new training or GPU. Starting point:
exact separately trained pentary and INT4 QAT V3 checkpoints
as in fa1cef45f50b04f0442aafb153f6ff0794d6bfb0. Their q/s data
is reused exactly; smaller storage alone is not an equivalence
claim. FP32 dense execution, tied embedding/head/norms unchanged.

Question: which transformer blocks can use pentary without losing
much quality relative to full INT4? Model has 30 layers of same
configuration, seven quantized matrices per layer. Starting with
all INT4, replace one complete layer at a time with its exact
pentary q/s, measure change in mean NLL from all-INT4 on tuning
data. Restore baseline before next swap. Ranking = NLL increase
per saved projected byte, ascending with layer id tie-break.
No tuning on final benchmark. This is one-block sensitivity,
not proof of independent effects; combinations evaluated separately.

Tuning: pinned WikiText-2 raw train, eight nonoverlapping 64-row
chunks from 201 evenly spaced candidates, exclude chunks within
64 rows of earlier eight calibration, 16 scale-only and 24 QAT
chunks (actual receipt starts); eight evenly spaced eligible
starts, first 128 tokens, no BOS, 1,016 scored next tokens.
30 ablations in three ten-layer calls; identical baseline each.
Freeze ranking, all layer assignments and storage budgets before
reading final benchmark outcomes. Arms: FP32 reference, all
INT4, 3/8/15/22/30 ranked pentary layer substitutions, uniform
15 (even indices 0,2,...28), worst-ranked 15 control. No per-arm
additional weights/scale precision, training or retuning.

Fresh independent final corpus: [LAMBADA OpenAI English test](https://huggingface.co/datasets/EleutherAI/lambada_openai/blob/900124bf3b8235c6daf21033af9948b3f07346c4/data/lambada_test_en.jsonl).
Publisher MIT metadata, card references modified MIT; use pinned
file locally, no text redistributed. Not WikiText or TinyStories;
upstream training overlap unknown. 64 evenly spaced documents
from 5,153, complete tokenizer outputs (assert 2..512 tokens),
no BOS, right padding masked; batch 4, no cache. Primary mean
next-token NLL/perplexity over all nonpadding next positions;
secondary top-1 across all tokens, and teacher-forced final
word token suffix exact match (NOT greedy multi-token standard
LAMBADA accuracy). Fixed tokenization, offsets, no generation.
Paired 10,000 sample percentile bootstrap over 64 examples,
seed 20261228, for PPL ratio, token top-1 and suffix accuracy
difference; token metrics weighted by number of scored tokens.
Experimental "near INT4" screen: upper PPL ratio interval <=1.05
and lower top-1 difference interval >=-0.01; this is not the
historic product 1% quality gate. Report all arms even if none
passes. Projected tensor bytes include canonical packed codes,
FP64 scales and same unchanged BF16 tensors. No native RAM,
latency or energy claim. No additional final tuning or GPU.
