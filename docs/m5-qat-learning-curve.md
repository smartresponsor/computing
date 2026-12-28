# M5 matched QAT learning curve (24 → 48 steps)

**Result: adaptive pentary improves and narrows the gap; not near INT4.** CPU-only research screen on SmolLM2-135M. All 72 additional steps, 18/18 segments, 8/8 heldout arms complete. Exact prior AdamW state retained; same new 1,536 teacher targets per arm (24 disjoint 64-row windows). No changes in group size, codebook, scale precision, rank, learning rates or optimizer. Teacher receipt 41baf2651f721371236c983aa0bd9449f7cdce9b90bcef22456c6730696e4334; frozen selection a371b9cf1ca89e6640715893de03ca0bb96a518292af76265d98c5977a8e65e8, signed f0c5ab85088d5072a20176a5fc8aa14a0c2cd391 before evaluation. One transport connection failure before adaptive step 32; verified no running process or new checkpoint/receipt prior to retry. No repeated completed segments.

128 new LAMBADA English documents, 10,374 next-token targets; excludes all 512 prior scored document IDs. Same corpus, not independent dataset. Exact packed streams decoded into dense CPU FP32 for scoring.

| Arm | PPL (lower better) | Token top1 | Projected tensor bytes |
|---|---:|---:|---:|
| Original BF16 | 25.7603 | 37.893% | 269030016 |
| Fixed pentary 24 | 89.8301 | 23.578% | 91529856 |
| Fixed pentary 48 | 91.5021 | 23.684% | 91529856 |
| Adaptive pentary 24 | 83.7507 | 24.475% | 91530276 |
| Adaptive pentary 48 | 77.7051 | 25.516% | 91530276 |
| INT4 24 | 32.4298 | 35.136% | 113095296 |
| INT4 48 | 33.0159 | 34.905% | 113095296 |
| Prior INT4 QAT | 31.3420 | 34.943% | 113095296 |

Adaptive 48/24 PPL ratio .92781 (paired document bootstrap 95% CI .91059–.94559), top1 +1.041 pp (CI +.556–1.539 pp): preregistered improvement PASS. Fixed ratio 1.01861 (CI .99575–1.04286) not significant improvement. INT4 ratio 1.01807 (CI 1.00833–1.02824) worsened. Adaptive-to-INT4 gap ratio (48 / 24) .91134 (CI .89352–.92957), top1 gap improves 1.272 pp (CI .657–1.906): preregistered narrowing PASS. Adaptive 48 vs fixed 48 PPL -15.08% (CI -17.25 to -12.88%), top1 +1.832 pp. Adaptive 48 vs strongest actual prior INT4 PPL ratio 2.47927 (CI 2.39058–2.56874), top1 -9.427 pp (CI -10.199 to -8.657); near-INT4 FAIL. Storage advantage is unchanged (21,565,020 bytes or 19.068% projected tensor payload). No claim of native throughput, RSS, quality equivalence, energy, product readiness, or SOTA. Longer training with unchanged hyperparameters can improve adaptive but does not establish convergence; additional steps not guaranteed to help. Next research should compare a bounded lower-LR continuation or a more realistic strong low-bit comparator with new independent corpus/seed and explicitly registered costs, rather than claiming a competitive model.

Evidence: qualification/m5-qat-learning-curve/receipt.json SHA256 7e3fa4e74a62a7402a58f50412dfa1aaad4d17d14ba0d1dea8ca6175785eff73; independent verifier rehashes all 18 checkpoints, 24 teacher arrays, exact final streams, computes paired ratios and intervals.

