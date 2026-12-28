# M5 — binary16 scale metadata screen (2026-12-28 UTC)

Preregistered commit 5fb4f1e5a2b371e5c6677932b84f0f5082986848; pre-outcome amendment e59b19429df431b157c9435dca39f5c5ce016d6a (initial document-grid overlap assertion failed before any model forward; deterministic next-unused correction, failure retained). [Protocol](../qualification/m5-scale-fp16/PROTOCOL.md), [receipt](../qualification/m5-scale-fp16/receipt.json), [verifier](../qualification/m5-scale-fp16/verify_receipt.py).

## Physical accounting and integrity

Exactly the original QAT V3 codes and positive FP64 scales of 210 eligible matrices per alphabet. Verified 630 packed-code digests, exact round trip of 318,504,960 integer codes, 4,976,640 scales converted to little-endian IEEE binary16. All finite and positive; greatest relative rounding error <=0.0004881. No adaptation. Canonical code and FP16 scale streams physically written and independently read by matrix offset, every SHA matches. The following actual code+scale streams exclude unchanged tensors and any format headers:

| Alphabet | Code bytes | FP16 scale bytes | Actual two-stream bytes | Projected model tensor bytes |
|---|---:|---:|---:|---:|
| Ternary | 21,565,440 | 3,317,760 | 24,883,200 | 81,576,576 |
| Pentary | 36,495,360 | 3,317,760 | 39,813,120 | 96,506,496 |
| INT4 | 53,084,160 | 3,317,760 | 56,401,920 | 113,095,296 |

Unchanged source BF16 embeddings/head/norm tensors add 56,693,376 bytes in every projected model budget. FP64 scale metadata was 13,271,040 bytes per model; FP16 saves exactly 9,953,280 bytes per arm (75% scale metadata), including INT4. Not native resident memory or a full model container. Actual serialized complete tensors and optimized native inference remain future work.

## Matched quality on fresh disjoint examples

64 previously unscored LAMBADA documents (same pinned corpus, distinct indices) / 5,295 scored next-token positions. Dense FP32 dequantized CPU inference; same integer weights and same tests, no GPU. Percent top1 is teacher-forced, not generation task accuracy. Original unchanged model: PPL 28.7524, top1 36.9405%, projected 269.030 MB.

| Configuration | FP64 PPL | FP16 PPL | FP64 top1 % | FP16 top1 % | FP16 projected MB | Noninferiority vs own FP64 |
|---|---:|---:|---:|---:|---:|---|
| INT4 | 34.6601 | 34.6474 | 34.2398 | 34.2398 | 113.095 | PASS |
| Ternary | 825.0068 | 825.0977 | 11.7469 | 11.7469 | 81.577 | PASS |
| Pentary | 101.3852 | 101.4217 | 23.0406 | 23.0217 | 96.506 | PASS |
| Ranked 3 | 37.0159 | 36.9739 | 33.7110 | 33.7299 | 111.436 | PASS |
| Ranked 15 | 49.5353 | 49.5349 | 29.6506 | 29.6506 | 104.801 | PASS |

All 5/5 preregistered paired FP16-v-FP64 noninferiority screens pass: maximum upper 95% PPL ratio 1.000458 (pentary), worst lower top1 change -0.000572 (pentary). No universal guarantee beyond this screen. Peak CPU process RSS 1,151,632 KiB is evaluator memory, not native inference.

Fair compact FP16 comparison to FP16 INT4: no competing arm passes the original near-INT4 screen. Closest ranked3 has 1,658,880 smaller bytes (1.47%), PPL +6.71% (95% interval +5.35..+8.16%), top1 -0.51 percentage points (95% -1.04..+0.04 pp). Ranked15 saves 8,294,400 bytes (7.33%) but PPL +42.97%. Pentary saves 16,588,800 (14.67%) but PPL is 2.927x and top1 -11.22 pp. Ternary savings larger but quality much lower. FP16 metadata alone is useful and should become the common baseline; cannot attribute common savings to the five-value alphabet. This is not comparison to optimized GPTQ/AWQ. Do not use previously scored data for further tuning.

Next decision: fixed-byte-budget finer individual-matrix allocation, screening on train-only disjoint windows, frozen ranking/assignments before fresh holdout. Use best matched compact INT4 baseline, consider a credible optimized comparator before product claims. Retain negative results. No master merge or production activation.

Local artifact custody: scale-fp16-v1 under the existing SmolLM2 pilot directory, with pure code / FP16 scale streams, per-matrix offset/digest manifests, all 11 individual receipts and logs. No tensor values or corpus text published. Receipt SHA-256 666d5176c23dcf7d354b3a2e2c9a19eafc62d671d90aee593abc6ba08c2c416f.

