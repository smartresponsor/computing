# M5 — exact 19-byte packed pentary group64

Preregistered signed commit 93ca4cc8578185a74204e3e4826962457e4720c9. [Protocol](../qualification/m5-pentary19/PROTOCOL.md), [Python encoder](../qualification/m5-pentary19/pack.py), [independent C decoder](../qualification/m5-pentary19/verify.c), [receipt](../qualification/m5-pentary19/receipt.json), [offline verifier](../qualification/m5-pentary19/verify_receipt.py).

## Exact packing result

For 64 five-state digits, 5^64 states require 149 bits. Therefore 19 bytes is the minimum fixed byte-aligned 64-digit group. Encode chunks of 27+27+10 digits in little-endian 8+8+3 bytes, rejecting each noncanonical integer >=5^27 or >=5^10. This is conventional radix packing, not a novel mathematical encoding. Payload 2.375 bits/weight vs 2.75 for 22-byte group64, compared with log2(5)=2.322 ideal entropy; FP16 group scale adds 0.25 bits/weight (2.625 total eligible payload). INT4 uses 4+0.25, ternary 1.625+0.25 from earlier formats.

Python fixture rounds 4,229 plus invalid tests; independent strict C fixtures 4,421 plus invalid tests. Exact decode parity across **1,658,880 groups / 106,168,320 integer digits / 210 matrices**; each old code digest and new stream offset/digest checked; no weight or scale value changes. Both physical streams verified.

| Payload | Old group22 | New group19 | Reduction |
|---|---:|---:|---:|
| Pure pentary code stream | 36,495,360 B | 31,518,720 B | 4,976,640 B (13.64%) |
| FP16 scales (unchanged) | 3,317,760 B | 3,317,760 B | 0 |
| Pure projected model tensor bytes | 96,506,496 B | 91,529,856 B | 4,976,640 B |
| Projected INT4 reference | 113,095,296 B | 113,095,296 B | 0 |
| Near-INT4 mixed matrix32 (18 matrices) | 112,542,336 B | 112,376,448 B | 165,888 B |

Actual mixed matrix32 code stream 52,365,312 B, scales 3,317,760 B; each matrix code/scale segment verified readback, with kind/offset/hash in receipt. Both pure and mixed projected model capacities add identical 56,693,376 BF16 unmodified tensor bytes, exclude container overhead and runtime states. Pure pentary projected 19.07% smaller than FP16 INT4, but previous pure pentary quality remains far inferior. Frozen near-INT4 matrix32 now saves 718,848 B (0.636%) relative to INT4 vs old 552,960 B (0.489%): +30% relative byte saving, still small absolute. All other frozen assignments' new size projections in receipt. No new allocation or quality retuning. Previously measured 3.02% PPL loss and 0.35pp token top1 loss for this matrix32 arm are carried by exact code/scale identity, NOT a new end-to-end inference result.

## Codec cost

GCC 13.3.0, -O3 C11 -Wall -Wextra -Werror -pedantic, CPU0 pinned. Resident arrays, initial exact full-stream warm parity; 7 alternating paired decodes, same digit output buffer, full memcmp outside timed interval. Old 22-byte strict scalar reference median **68.366 ms**, range 64.935–71.890 ms; dense19 median **158.682 ms**, range 149.636–168.532 ms; ratio of medians 2.321x, median paired ratio 2.338x. All seven pairs validate exact output. These are codec-only unpack timings for unoptimized scalar C implementations, not GPU, native fused kernel, model throughput, loading PCIe or energy measurements. Dense19 saves physical storage but costs more decode in these implementations. Do not substitute dense19 for latency-sensitive execution without native measurement; storage and execution encodings may differ.

The first metadata verifier wrote a valid JSON receipt then failed equality on read-back because Python tuples serialized as JSON arrays. Corrected verifier to use lists in memory; exact unchanged receipt re-verifies; no benchmark or packing rerun. Receipt SHA-256 a3aad93dc4a93d5447b6b1c0410898f2a418cd824811a5685c08a42a409393de.

Next decision: test improved five-level fitting / trained or activation-aware adjustable spacing (prior art exists, e.g. MAE adaptive levels), with a common compact INT4 control and held-out quality, before optimizing a native decoder. No first-invention claim. No new training, model inference or GPU, no master changes, no activation. Raw packed streams, manifest, compiled C verifier and paired timing logs held locally outside Git.

