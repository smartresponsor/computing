# M5 — First real-model CPU smoke (BitNet b1.58 2B4T)

Status: **two real-model CPU smoke runs PASS**, exact repeated output text.
Owner GO 2026-12-27 20:21 CST after E30 to obtain the model and run CPU
inference. Preliminary reference-only M5 evidence, not E20 integration,
E21 quality PASS, a production benchmark, a new GPU grant or release.

## Artifact and integrity

Microsoft [model card](https://huggingface.co/microsoft/bitnet-b1.58-2B-4T)
and [original GGUF](https://huggingface.co/microsoft/bitnet-b1.58-2B-4T-gguf/blob/9f43072f69492cbd5bc5d5ebb085fec519686a93/ggml-model-i2_s.gguf).
Model card MIT. Immutable revision 9f43072f69492cbd5bc5d5ebb085fec519686a93,
file ggml-model-i2_s.gguf, exact size 1,844,472,032 bytes,
SHA256 13939ce5030319a35db346e5dba7a3a3bd599dfc18b113a2a97446ff964714c5.
Remote metadata, downloaded length and local SHA256 all match.
Stored outside Git on Gold in `~/smartresponse/models/bitnet-b1.58-2B-4T/`;
weight file read-only. Neither weights nor executable are published.

GGUF v3 architecture bitnet-25, 333 tensors, including 210 I2_S;
521,011,200 packed bytes scanned, all packed regions nonuniform against
all-0x00/0x55/0xaa/0xff patterns and finite nonzero scale field.
No suspect whole-tensor uniform patterns. This structural check does
not establish full tensor correctness or model quality. The actual
loader reports n_embd=2560, n_ff=6912, 30 layers, context training=4096
and 2.74 B reported params (not substituted for the model's marketing
name). [Tensor scan](../qualification/m5-bitnet-smoke/gguf-tensor-scan.json).

## Engine provenance and CPU-only boundary

Earlier E03 comparator pin BitNet 0b341e582afbf9e1011f24744b554c96a3477eb5
and fork 390c307752ab78fd8189f359d6954c9ba1be74af compile with a local
scope-only correction for src1_cont when llamafile is disabled, but
that fork does not register the older bitnet-25 architecture. The
partial build was stopped; the patched engine **was not used** for
inference. The original archived model requires its matching era
runner rather than silently renaming the GGUF metadata.

Successful reference: official
[BitNet release-era source](https://github.com/microsoft/BitNet/tree/fd9f1d6e46b476d449417d49851f50a569165835)
and pinned llama.cpp submodule a8ac7072ae02ffd68b4b661db0ebd2689fb82b7f.
This native runner explicitly registers bitnet-25. No tracked source
modification. Generated upstream disabled-LUT header/config using
the source-pinned codegen_tl2.py with BitNet original setup parameters;
BITNET_X86_TL2=OFF, ARM TL1=OFF, no CUDA/Vulkan, AVX2 ON, AVX512 OFF,
native tuning OFF, BLAS/OpenMP/llamafile OFF, server and CURL OFF.
CMake 3.31.6 wheel SHA256
1c8b05df0602365da91ee6a3336fe57525b137706c4ab5675498f662ae1dbcec
verified against PyPI metadata; no global install. GCC 13.3.0.
CPU-only build completed; historical local-only runner not admitted for
network-facing use. Binary SHA256
ca54daa79803717179fadfba4e490650b939e2ca0e4dd725b15c41090003cda6.
libllama SHA256 0180f251b2f23a8a6cd04cbd2ff3b9c79ce65f11a45a519a557ecccd9751d1f7;
libggml SHA256 08df14951e6864f52da139a532654d71f9d427ca412601b244d32609de9c7d89.

## First real inference and exact text repeat

Gold Intel i7-9750H, 6 cores / 12 logical, 7.4 GiB RAM.
Process limit 4,608,000 KiB virtual, 65-second timeout,
two threads for decode and prefill, context 128, batch/ubatch 16,
12 predicted tokens, greedy temperature 0, stdin closed, no warmup,
GPU layers 0 and CUDA_VISIBLE_DEVICES empty. No GPU queries or runtime changes.

Prompt: `The capital of France is`.

Both runs generated the same text, starting "Paris. Paris is a city
that is known for its rich"; exact stdout SHA256
9c6825cb847deaefb26c6523c0abc845e4ed33b8ce9d66e0ef63c5d6b4009756.

| Run | Load ms | Prompt tokens/s | Decode tokens/s | Process wall s | Peak RSS KiB | Exit |
|---|---:|---:|---:|---:|---:|---:|
| First observed | 3156.42 | 16.71 | 8.23 | 4.71 | 1882168 | 0 |
| Repeat | 1397.23 | 20.95 | 8.03 | 2.97 | 1882596 | 0 |

Runner timing denominators: prompt eval 6 tokens, decode 11 eval
runs, 12 predicted tokens; process wall includes startup/load/cleanup.
Repeat benefits from filesystem/cache state; neither run is a
controlled cold-cache comparison, no p95/tail or energy claim.
One simple prompt and an exact greedy text repeat establish functional
smoke only, not robust quality or mathematical parity with Computing.
No inference kernel from Computing was substituted.

Raw evidence and checksums in [qualification/m5-bitnet-smoke](../qualification/m5-bitnet-smoke/).
Next: preregister fixed real model workload and quality metric, compare
same model and unchanged weights against stronger compatible OSS paths,
then instrument one real operator and compare exact integer outputs
where semantics allow. Only when this is justified, integrate into
the model and compare actual inference. GPU remains held.
