# Group-level INT4-distilled pentary allocation

Complete: 1,658,880 groups (106,168,320 weights) across 210 matrices, 21/21 fit batches, five exact packed formats, 9/9 holdout modes, 128 new LAMBADA documents / 10,522 tokens. 16 new ranking windows/2048 activation observations per matrix and eight other confirmation windows. Four ratios per group, ranking by activation-weighted diagonal disruption to frozen INT4-96. No QAT, GPU, service or deployment. Preregistered `9226329332cbfc59732ee92fa7dd1835dd229617`, selection frozen `4fd914816dbb1193fa205d02c0045729d23662bf`. Format map + ratio indices counted exactly. 5/5 independently verified byte parity of unselected INT4 codes, chosen pentary codes, scales, ratio tags. This measures a frozen tensor representation, not native mixed-format execution.

| Mode | Projected bytes saved vs INT4 | PPL | Token top1 | Projected tensor bytes |
|---|---:|---:|---:|---:|
| reference | — | 27.7189 | 37.132% | 269,030,016 |
| prior-int4 | 0.000% | 33.5318 | 35.326% | 113,095,296 |
| int4-96 | 0.000% | 33.9528 | 34.851% | 113,095,296 |
| mixed-96 | 5.085% | 39.0052 | 32.912% | 107,344,675 |
| group1 | 1.000% | 35.1264 | 34.357% | 111,964,340 |
| group2p5 | 2.500% | 37.2437 | 33.720% | 110,267,901 |
| group5 | 5.000% | 41.6048 | 32.560% | 107,440,525 |
| group10 | 10.000% | 53.8658 | 29.823% | 101,785,760 |
| random5 | 5.000% | 44.4310 | 31.391% | 107,440,525 |

**Ranking benefit PASS at equal bytes:** group5 vs random5 PPL −6.36% (95% CI −8.04..−4.55%), token top1 +1.169 pp (CI +0.662..+1.687). This shows the score contains useful selection signal beyond random allocation. Group1 is within matched INT4 near gate (PPL +3.46%, CI +2.84..+4.07%, top1 lower bound −0.862 pp), but not vs strongest prior INT4. No candidate meets the strict dual gate. Primary group5 practical gate FAIL: PPL +22.54% vs INT4-96 (CI +20.68..+24.47%); relative to earlier joint mixed96, PPL +6.66% (CI +4.90..+8.48%), so the finer granularity alone did not outperform the jointly trained matrix allocation. The previous comparator is not precisely equal bytes (5.085% vs 5.000%). Five percent cost requires 459,775 pentary groups, retaining 1,199,105 exact original INT4 groups, 207,360 B format map, 114,944 B ratio tags. Actual projected saving: 5,654,771 B.

This is a negative practical result and positive ranking/format result, not proof that pentary is intrinsically inferior. Do not infer a universal conclusion across model architectures or training regimes. Model quality, true runtime memory, native throughput and energy are separate. Recommendation: stop escalating small repeated post-training conversion screens without a new hypothesis; either qualify a native mixed-group training regime at materially larger data/compute with fair controls, or pivot to native low-bit model/operator execution where numerical correctness and actual performance are measurable. Preserve all failed gates for research publication.

[Protocol](../qualification/m5-group-allocation/PROTOCOL.md) · [selection](../qualification/m5-group-allocation/selection.json) · [paired receipt](../qualification/m5-group-allocation/receipt.json) · [byte parity receipt](../qualification/m5-group-allocation/payload-receipt.json) · [verifier](../qualification/m5-group-allocation/verify_receipt.py)
