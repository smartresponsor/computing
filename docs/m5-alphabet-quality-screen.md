# M5 — Matched real-model ternary/pentary quality screen

**Decision: both naive post-training low-bit arms fail quality;
pentary is directionally better, not deployable.** This is the first
alternate-model quality measurement, distinct from the previous
same-model BitNet parity. Followed the signed
[preregistration](../qualification/m5-alphabet-screen/PROTOCOL.md)
at 94c89ac9b4aa17697011dc5d404d36b644013df6. No evaluation-driven
scale tuning or changes after preregistration.

[SmolLM2-135M base](https://huggingface.co/HuggingFaceTB/SmolLM2-135M/tree/93efa2f097d58c2a74874c7e644dbc9b0cee75a2)
(Apache-2.0), original BF16 safetensors widened to FP32; same tokenizer,
CPU engine, and 16 disjoint 256-token windows from the pinned
[Salesforce WikiText-2 raw test](https://huggingface.co/datasets/Salesforce/wikitext/tree/b08601e04326c79dfdd32d625aee71d232d685c3)
(4,080 scored tokens per path). All 210 attention and FFN matrices,
106,168,320 weights, not embeddings/tied head/norms, are quantized with
the same fixed group64 weight-only MSE rule. Both discrete streams
passed exact lossless packing and roundtrip for every group.
No GPU, no fine-tuning, no activation quantization, no custom kernel.

| Representation | Perplexity (lower better) | Top-1 next-token accuracy | Projected stored tensor MB |
|---|---:|---:|---:|
| Original BF16 weights, FP32 execution | 26.7025 | 40.17% | 269.030 |
| Ternary (3 levels) | 9,024,083 | 0.147% | 91.530 |
| Pentary (5 levels) | 32,669 | 2.794% | 106.460 |

Storage is a calculated, packing-roundtrip-verified tensor payload
including 64-bit group scales and unchanged BF16 tensor bytes.
It is not a full serialized checkpoint, RSS, or measured runtime
memory. Ternary/pentary projected savings 66.0%/60.4% versus original
tensor bytes. Pentary costs 16.3% more than ternary herein.
Relative Frobenius weight error 44.31% vs 28.98%, zero fraction
47.26% vs 34.30%, clamp fraction 6.55% vs 3.53%.
Pentary perplexity ratio relative to ternary 0.00362 (paired 95%
descriptive bootstrap interval 0.00118–0.01157), but remains
~1,223x the original model. Top-1 delta vs ternary +2.65 percentage
points (interval +1.86 to +3.41). Both are severely degraded relative
to the original; none qualifies the owner's historical 1% quality bar.
The dataset pilot and uncertainty are exploratory; top-1 token
accuracy is not question-answering accuracy or human evaluation.

All three use dense FP32 execution after dequantization; this screen
cannot establish native low-bit inference latency, RAM, power or
throughput advantages. The [full receipt](../qualification/m5-alphabet-screen/receipt.json)
includes per-matrix errors, hashes, per-window metrics, timing and
paired bootstrap results. Raw weight/data artifacts remain locally
on Gold; no redistribution. Exact pinned wheels and source are
retained in the qualification directory. No model graphs in production
were modified.

## Next decision

Stop naive global PTQ at this scope. Investigate an explicitly
preregistered, *disjoint* calibration or quantization-aware adaptation
pilot with the same high-precision parent, equivalent training budget
for both alphabets, conventional INT4 quality/size comparator, and
fresh held-out evaluation. This diagnoses recoverable model quality
rather than expanding numerical kernel tests. Training cost and
equivalent-quality economics remain unknown. A natively low-bit
trained BitNet is not evidence for naive ternary conversion of
SmolLM2. No GPU trigger, new training, or release authorized by this
receipt.
