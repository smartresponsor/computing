# F2b — exact independent 19-bit layout: results

Prospective protocol a6c82c0d76c77c7473972f6dee58e54da3cd5221. All 106,168,320 digits match independent strict group22 and existing group19; 390,625 exhaustive 8-digit block values plus 16 invalid field fixtures; 192 exact scaled integer output vectors (168 timed, 24 warmup). Code stream 31,518,720 bytes (same as original group19, 13.64% smaller than group22; inclusive of FP16 group scales 12.5% smaller). No new weight or quality evaluation.

| M×K, B | materialized22 ms | materialized8 ms | predecoded ms | local22 ms | local19 ms | local8 ms |
|---|---:|---:|---:|---:|---:|---:|
| 576x1536x1 | 0.614 | 0.552 | 0.151 | 0.605 | 0.807 | 0.718 |
| 576x1536x4 | 0.745 | 0.736 | 0.286 | 0.902 | 1.081 | 1.011 |
| 1536x576x1 | 0.563 | 0.554 | 0.106 | 0.610 | 0.812 | 0.757 |
| 1536x576x4 | 0.763 | 0.813 | 0.612 | 0.920 | 1.096 | 1.027 |

Local8 reduced same-run local19 medians by 6.3–11.0%, but remained 11.7–24.0% slower than local22 and 26.4–37.3% slower than its own materialized version. The materialized8 medians range from 10.0% faster to 6.5% slower than materialized22, with appreciable system noise in retained timed rows. Do not interpret as statistically demonstrated superiority. Preregistered gate FAIL. Close Gold CPU optimization (not the GPU hypothesis). The independent blocks eliminate the 64-bit divisor in this decoder and preserve size, which supplies a distinct motivation for a GPU lane-oriented experiment. Evidence does not establish any actual GPU speedup.

## F3 prospective boundary

A separate test could evaluate whether parallel 32-bit field extraction and group-local LUT decoding counteract the dense radix penalty on GPU. Compare same frozen matrices/layouts with identical integer-scaled dot/output bytes and same reduction precision: group22, prior group19, blocks8, prepared/unpacked execution. Use 32-bit group dot and checked exact int64 FP16 scale units; avoid assuming tensor cores on the particular GTX1650 Max-Q. Report setup, host-device copy, kernel+sync, output readback, cleanup and warm resident execution separately; verify output bytewise, no fallback disguised as acceleration. No live experiment until actual SM75 build/toolchain and protected gate/IPC fixture qualification; CUDA compiler/ptxas not found in Bootstrap PATH or /usr/local/cuda*/bin on read-only review. Existing held supervisor path must remain unchanged (including all thermal, timeout and cleanup gates); owner must approve a fresh bounded experiment after offline qualification. No F3 performance claim, no re-opening M5, no master or runtime changes. If compiler/admission unavailable, defer to R730 or an appropriately qualified CUDA host, not additional Gold CPU polishing. F3/F4 remain hold pending new gate; F5-F7 follow the distinct P11/E22 CPU/NUMA/capacity/economics scope.

Source: F2B-PROTOCOL.md, f2b.c, f2b.log, f2b-receipt.json, F2B-SHA256SUMS. Raw binary and 31.5MB repacked payload remain on Gold outside Git; exact hashes in receipt. No raw model bytes committed. FLUTE and NVIDIA references in protocol; no claim of original radix mathematics.
