# M5 — First real BitNet operator parity and timing

Status: **exact parity PASS** for one real model operator, measured CPU
comparison, no GPU or whole-model replacement. This is isolated E20
preparation, not a model-quality qualification or a production backend.

E30 and [first CPU inference](m5-bitnet-first-model-smoke.md) preceding
evidence: signed commit 7306d9a3669835945f3ad6182d73501fbb544194.
The owner directed continuation to the actual operator. All work was
CPU-only via Bootstrap on Gold; the model and existing runtime unchanged.

## Real workload identity

- Model: Microsoft BitNet b1.58 2B4T original I2_S GGUF revision
  9f43072f69492cbd5bc5d5ebb085fec519686a93, SHA256
  13939ce5030319a35db346e5dba7a3a3bd599dfc18b113a2a97446ff964714c5.
- Reference engine: original BitNet fd9f1d6e46b476d449417d49851f50a569165835,
  llama.cpp a8ac7072ae02ffd68b4b661db0ebd2689fb82b7f, exact libraries
  from first-model smoke. No changes to tracked upstream sources.
- Prompt `The capital of France is`, actual tokenizer IDs
  128000,791,6864,315,9822,374, one real decode batch of six; n_ctx 128,
  two CPU threads for capture, no warmup or generation.
- Graph node `ffn_up-0`, source `blk.0.ffn_up.weight` (I2_S) and
  `ffn_norm-0` (FP32), output FP32 6×6912. Matrix B=6, M=6912,
  K=2560. Exactly one callback; read-only observation through
  public GGML backend evaluation API. Decode exit 0.
- Full raw weights, activations, and outputs retained locally outside
  Git under model directory tools-src/real-operator/capture.ltBtbr.
  [Digest receipt](../qualification/m5-real-operator/receipt.json).
  No weights or activation payloads published.

## Independent derivation and correctness

Actual captured packed-weight payload SHA256 matches the earlier
GGUF whole-tensor scan for the same named tensor. Independent
I2_S planar decoding extracts 0/1/2 codes as -1/0/+1, rejects reserved
3; 17,694,720 logical values, 5,483,264 negative / 6,728,637 zero /
5,482,819 positive. Weight scale 1.8309355974197388. Independent
per-token FP32 absmax/round-to-nearest-even/clamp quantization matches
the upstream exported quantizer exactly on all 15,360 activation
bytes, scales and sums. The independent scalar C++ reference
computes i64 dot over signed decoded values, then the exact ordered
FP32 epilogue `(float(sum) / act_scale) * weight_scale`.

**Results:** 41,472/41,472 scaled FP32 outputs bit-identical to
captured upstream tensor, max absolute/relative error 0.
The existing Computing PreparedQuintrit explicit wide AVX2 path
matches all 41,472 exact i64 sums in each of five repeats.
The full candidate input FP32 quantization, prepared-weight
kernel and FP32 epilogue also matches the actual upstream raw bytes
in five repeats. Exact integer output SHA256
2727e29516de633cd52607c0d636b3eab48526af81a5345039150a936cd0d984;
exact FP32 output SHA256
63ddf0175b1305764434dbd79d813709bdc0c073ea67d66518117b8b57dbf04f.
No fallback. Rust 1.101.0, pinned Quintrit 7069d80c91de34178204a7baf1ee915bff62ef1c,
offline locked release, fmt and Clippy -D warnings passed for final
two harness examples. No CPU backend implementation changed.

## Timing screen (single thread, same captured input and weights)

Upstream: isolated GGML mul_mat graph, already-loaded I2_S weight
and FP32 input, five successful graph computations with exact
output comparison outside timed interval. Candidate: PreparedQuintrit
already prepared, per-call FP32 quantize, exact kernel API + FP32
epilogue, validation against reference outside timing. Both single
thread (GGML threads=1; Rayon=1). Candidate includes output-vector
allocation; upstream graph can reuse its tensor. No cold-cache
control or randomized order; descriptive medians, not robust p95.

| Path | Median ms | Min–max ms | Notes |
|---|---:|---:|---|
| Reference native GGML operator | 10.078 | 8.627–10.974 | Includes activation quantization and epilogue |
| Computing Quintrit integer API | 10.456 | 10.071–12.148 | Quantized input, no FP32 epilogue |
| Computing Quintrit full operator | 11.314 | 11.217–12.566 | Includes FP32 input quantization and epilogue |

Candidate warm full median ~12.3% slower than reference. Prepared
transform measured 184.582 ms (full operator example), excluded
from warm median, must be priced for one-shot/reuse. Candidate retains
3,538,944 prepared bytes versus I2_S payload 4,423,680 (+32 trailer).
This is 20% smaller packed weight representation only; no inference-RSS,
end-to-end latency, energy or cost advantage claimed. One earlier
timing series before final lint refactor also retained locally;
the table uses the final qualified source only.

## Decision

A real model layer has exact compatible semantics, so an eventual
custom operator integration is feasible. **Do not replace the
production/model-graph operator on speed grounds yet**: the first
real prefill operator favors the historical native GGML reference.
This is not a measured full-model selection policy. The runtime
graph was never changed: the alternative computes the same captured
operator offline, not the rest of the model, so observed parity does
not yet establish full-graph replacement. Next small useful step:
real autoregressive B=1 operator observation on the same model
and an explicit bounded, one-operator graph substitution proof only
if the result justifies the work; then compare entire model. Do not
add synthetic shapes. No GPU authorization or production changes.
