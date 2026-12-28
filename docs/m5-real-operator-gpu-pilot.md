# M5 — Real autoregressive operator GPU pilot

**Result:** 3/3 paired cases, 6 actual GPU launches, exact parity.
Bounded client verification only; protected raw host-safety audit was
not independently repeated. No full-model GPU execution, graph change,
production readiness, automatic dispatch or new authorization.

Same actual BitNet B1 FFN-up tensor, M=6912, K=2560, as
[the CPU comparison](m5-real-operator-b1.md). No synthetic tensors.
The held worker embedded the canonical 3,538,944-byte packed model
weights plus captured activation and reference; only the exact fixed
registry case was admitted, three ordered repeats. One weight upload,
two guarded launches per pair and zero final live device bytes.
One owner activation, then all three cases executed via Bootstrap MCP.
No retry. Offline default/feature checks, source build and held refusal
passed; 60 supervisor tests per configuration and profile negatives
(6 admission, 3 bind, 4 wire) passed.

## Evidence

[Hash-only client receipt](../qualification/m5-real-operator-b1/gpu-pilot-receipt.json)
binds the grant, exact kernel worker and supervisor, per-pair timing
and raw log digests. Independently compared all six returned integer
buffers byte-for-byte to the previously captured scalar oracle.
Applied the same independently verified FP32 epilogue
(float(sum)/activation_scale)*weight_scale, rounding each operation
to FP32; all six outputs equal the upstream captured float bytes.
41,472 exact integer elements, 41,472 exact reconstructed FP32 elements,
331,776 integer result bytes, 201 sensor samples. All three socket roles
showed 3 accepted, 0 connected; worker/sensor/coordinator cleanup
reported removed in each receipt, no active GPU role afterward.
The separate protected raw audit is not being inferred from client
receipts. [Historical artifacts](../qualification/m5-real-operator-b1/gpu-pilot/README.md).

## Timing on Gold (GTX 1650 Max-Q)

| Path / interval | Median ms | Samples |
|---|---:|---:|
| GGML CPU full operator, pinned B1 | 0.576 | 15 |
| Existing Quintrit CPU full operator, pinned B1 | 0.705 | 15 |
| GPU cold integer API | 4.390 | 3 |
| GPU warm integer API | 2.123 | 3 |
| GPU host preparation per pair | 553.336 | 3 |
| GPU context initialization per pair | 376.362 | 3 |
| GPU full pair wall | 1080.482 | 3 |

GPU warm integer API excludes FP32 activation quantization and
epilogue, unlike the CPU full operator. GPU warm observations range
1.917–2.177 ms; even this narrower interval is ~3.7x the reference
CPU full operator median. Three exploratory pairs on this one
machine, not a universal GPU performance conclusion.

## Decision

Keep CPU-first; do not replace this model operator or extend GPU
campaigns on this shape merely to collect more numbers. Preserve
the verified representation and interoperability; pursue native
server CPU/memory comparison or a different real workload with a
demonstrated gap. The experiment produces a credible negative
performance result and exact portability evidence, not model
acceleration. No new live authorization follows.
