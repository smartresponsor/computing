# M5 — Actual autoregressive B=1 operator

Status: exact real decode parity PASS. Same model and engine as
[prefill B=6](m5-real-operator-parity.md), baseline commit
ea2ac6e59529d0bdf3749c28ddfafdb50dc68bce. No GPU or model-graph
replacement. Owner GO for actual decode check 2026-12-28 UTC.

## Real workload

The CPU reference runs the exact six-token prompt and retains its
KV cache. From actual final prefill logits, greedy argmax selects
token ID 12366, text " Paris". The next decode call submits that one
token at position six, with the same context/cache and no warmup.
An armed, read-only evaluation callback observes exactly one
`ffn_up-0` node on that second decode (not a token fabricated by a
test, not the prefill node). Both decode calls succeed.
Node dimensions B=1, M=6912, K=2560; I2_S weight raw SHA256
f6988d2badaa030c1b96032fa19b1da47665ee597951e93a12a7953151ec54ff
equals the original B=6 capture byte-for-byte.

Independent decode and quantization preserve all 2,560 real signed
activation bytes and the reference scale/sum. Scalar exact i64 and
FP32 epilogue match **6,912/6,912 output floats bit-for-bit**.
Computing's existing explicit PreparedQuintrit wide AVX2 path
matches all exact i64 sums and final FP32 outputs in five repeats.
No fallback. Exact i64 SHA256
16bb585f5f8512bc2217814b85355aa4651deddb7542011f9e7b04125504bd2c;
exact FP32 SHA256
e579e46343264e9743320b266f35d4d8c1a83b4b9ef318f3b2fa0d01a59b1de8.
Final source formatted, Clippy -D warnings and locked offline
release build passed. Raw artifacts retained on Gold outside Git,
tools-src/real-operator/capture-b1.yuOAQh.
[Receipt](../qualification/m5-real-operator-b1/receipt.json).

## Matched CPU-only timing observation

Initial single-thread unpinned five repeats: reference median 1.896
ms, candidate full operator median 2.116 ms, reference high
environment variability. To reduce migration bias, the same real
tensor was reused (not generated) in three alternating process
pairs on allowed logical CPU 0; fixed single-thread GGML and
Rayon=1, order ref/candidate, candidate/ref, ref/candidate;
five exact timed calls per process. No new model or GPU runs.
Reference is same GGML mul_mat including quantization/epilogue;
candidate includes FP32 input quantization, prepared exact CPU
kernel and FP32 epilogue. Reference reuse of graph allocation
and candidate allocation not identical; weight preparation
excluded from warm observations for both. Validation outside
timed API. All 15/15 calls on each path match exact captured bytes.

| Path | Median ms | Min–max ms | Count |
|---|---:|---:|---:|
| Reference GGML | 0.576 | 0.454–4.889 | 15 |
| Computing Quintrit full op | 0.705 | 0.620–1.155 | 15 |

Candidate median is ~22.4% slower; reference shows substantial
run-to-run/system-state variation, and medians are not a production
tail claim. Candidate preparation 79.7–210.6 ms outside warm
interval; prepared representation is 3,538,944 vs 4,423,680 raw
I2_S payload bytes (20% smaller packed representation, no model RSS
or energy advantage measured). One forum/user report about weights
has not been treated as fact: exact original artifact and actual
operator outputs are proven for this scope.

## Implication and next decision

Both real prefill B=6 and autoregressive B=1 are exact and the
warm reference median is lower than our current Quintrit path.
This validates semantic portability, not a performance reason to
swap the operator. The density gain is inherited from the existing
5-trit encoding, not a new Computing kernel discovery. Do not
claim that we accelerated an LLM or modify its default graph.
The next useful experiment is a decision-focused, real workload
comparison: qualify a candidate that could address a demonstrated
gap (e.g. actual server CPU ISA/memory or a separately authorized
real GPU offload against the strongest reference), or stop custom
operator investment in this shape. If a candidate wins, perform a
bounded one-node graph substitution, then measure end-to-end
quality, latency and peak memory. No new synthetic campaign
or GPU authorization follows from this receipt.
