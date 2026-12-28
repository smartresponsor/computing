# M5 alphabet screen — preregistered exploratory quality experiment

Owner GO 2026-12-28 UTC for a matched three-representation screen.
Hypothesis: five signed levels preserve more language-model capability
than three levels at identical grouping, while reducing storage versus
the original 16-bit checkpoint. This is alternate-model quality, NOT
same-model exact parity. The historical <=1% product-quality gate is
not being declared passed by this small exploratory screen.

Source: [SmolLM2-135M base](https://huggingface.co/HuggingFaceTB/SmolLM2-135M/tree/93efa2f097d58c2a74874c7e644dbc9b0cee75a2),
Apache-2.0 weight/model card, original BF16 safetensors, 269,060,552
bytes, SHA256 80521b40281d6ce74e35c9282c22539e75aa0ac8578892b2a59955ef78d55da1.
Tokenizer/config pinned via Git blob digests; downloaded SHA256
recorded in receipt. No remote model code or pickle.

Data: [Salesforce WikiText-2 raw test](https://huggingface.co/datasets/Salesforce/wikitext/tree/b08601e04326c79dfdd32d625aee71d232d685c3),
SHA256 5f1bea067869d04849c0f975a2b29c4ff47d867f484f5010ea5e861eab246d91.
Pinned card body describes CC BY-SA 4.0; metadata lists CC BY-SA 3.0
and GFDL. Attribution preserved, test data held locally; no corpus or
derived model redistribution. No claim about training-data contamination.
No calibration or tuning on the test corpus: weight-only MSE scale
search fixed BEFORE evaluation.

Three paths: same original checkpoint widened to FP32, versus ternary
{-1,0,1} and pentary {-2,-1,0,1,2} weights dequantized to FP32.
Quantize all 7 attention/FFN linear weight matrices in each of 30 layers
(210); tied embedding/output head and RMS norms unchanged. Exactly same
FP32 activation and PyTorch dense CPU execution in all arms. No QAT,
no GPU, no custom native kernel, no inference speed/memory win claim.
Group 64 contiguous weights along each row, positive FP64 scales,
nearest ties away from zero, saturating, all-zero scale 1.0.
For level bound L, seven scales maxabs/L times
[1, .875, .75, .625, .5, .375, .25]; select minimum squared weight
error in FP64, ties keep larger scale. Record MSE, relative Frobenius
error, zero and clamp rates, worst layer and exact packed roundtrip.
For storage, per-group canonical base3 5/byte or base5 3/byte; pad with
zero weight, plus 8-byte scale. Record eligible payload and scale bytes
separately, plus unchanged checkpoint tensor bytes (BF16). Not on-disk
model RSS or latency: float dequantized simulation uses dense FP32.

Primary metric: mean next-token cross-entropy and perplexity exp(NLL)
on 16 disjoint 256-token windows evenly spaced across tokenized test
split (255 scored tokens each, 4080 total). Tokenizer pinned, no BOS,
fixed window indices, positions reset at each window. Secondary:
teacher-forced top-1 exact next-token accuracy. CPU execution with
four threads, same configuration; timing merely dense simulation and
reported separately, not a native performance comparison.
Paired percentile bootstrap over 16 windows (10,000 replicates, seed
20261228) for perplexity ratio and accuracy difference; descriptive
uncertainty only because adjacent corpus topics may be correlated.
Report all results, no post-hoc scale/group tuning. If both low-bit
arms fail materially, stop and consider disjoint calibration or QAT;
if pentary improves, investigate quality/size frontier vs ordinary
quantization before any commercial claim. No automatic GPU or rollout.
