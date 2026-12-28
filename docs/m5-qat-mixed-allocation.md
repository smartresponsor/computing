# Mixed INT4/adaptive pentary allocation from QAT72

Completed CPU-only screen: 210/210 individual matrix swaps, 14/14 ablation batches, 9/9 frozen allocation/reference evaluations, 128 previously unused LAMBADA documents / 10,177 scored tokens. No training, GPU or production activation. Five fixed nominal budgets, exact DP, real two-byte sidecar per selected matrix. Calibration exclusively used four fresh WikiText2 windows; four disjoint confirmation windows and untouched heldout were not used for selection. Strict comparison to both matched INT4-72 and stronger prior INT4.

| Mode | Adaptive matrices | Projected tensor-byte saving | PPL | Token top1 | Matched INT4 near gate | Dual near gate |
|---|---:|---:|---:|---:|---|---|
| reference | — | — | 26.0162 | 37.339% | — | — |
| prior-int4 | — | — | 31.0928 | 34.951% | — | — |
| int4 | 0 | 0.000% | 31.9144 | 34.912% | PASS | PASS |
| mix32 | 17 | 0.636% | 32.5809 | 34.411% | PASS | FAIL |
| mix64 | 30 | 1.271% | 33.4418 | 34.096% | FAIL | FAIL |
| mix128 | 43 | 2.542% | 34.5436 | 34.067% | FAIL | FAIL |
| mix256 | 68 | 5.085% | 37.1999 | 32.701% | FAIL | FAIL |
| mix480 | 105 | 9.534% | 43.8211 | 30.795% | FAIL | FAIL |
| adaptive-all | 210 | 19.068% | 72.0958 | 26.137% | FAIL | FAIL |

The only mixed candidate meeting the matched INT4 near gate is mix32 (17 of 210 matrices, 718,814 bytes, 0.636% saving). Matched PPL +2.09% (95% CI +1.50..+2.68%), top1 −0.501 pp (CI −0.909..−0.116 pp). Against stronger prior INT4, PPL +4.79% (CI +3.37..+6.24%) and top1 −0.540 pp (CI −1.042..−0.039 pp), so the strict dual gate fails. No nonzero tested allocation passes both; 5% practical gate FAIL. The 5.085%-saving mix256 sacrifices 16.56% PPL vs matched and 19.64% vs strongest prior INT4. No claim of production quality, measured memory savings, throughput or energy.

## Additive proxy error and confirmation

The ranking calibration objective predicts gains that do not survive independent confirmation. Actual combined delta NLL on the same 508 ranking positions measures interaction error directly; separate confirmation delta is a generalization check, not the same-data proxy error.

| Mode | Additive predicted delta NLL | Actual ranking delta | Interaction/proxy error | New confirmation delta vs INT4 |
|---|---:|---:|---:|---:|
| int4 | 0.000 | 0.000 | 0.000 | 0.000 |
| mix128 | -57.300 | -39.835 | 17.464 | 53.213 |
| mix256 | -51.601 | -14.937 | 36.663 | 79.592 |
| mix32 | -33.346 | -33.541 | -0.196 | 10.229 |
| mix480 | 5.693 | 74.998 | 69.305 | 172.074 |
| mix64 | -47.124 | -41.026 | 6.098 | 27.956 |

Small-budget proxy error is modest but rises at larger budgets; even mix32 goes from −33.54 NLL on ranking to +10.23 on confirmation. This argues against more exhaustive frozen single-matrix swaps with only 508 ranking targets. It does not establish that pentary is intrinsically uncompetitive. Next useful experiment: *joint* mixed QAT at a declared size budget (e.g. mix256, ≥5% projected saving), after selecting on a larger calibration set, train all interested arms comparably without reusing the evaluation splits and compare to the strongest trained INT4. Preserve the negative result; no deployment decision implied.

[Protocol](../qualification/m5-qat-mixed-allocation/PROTOCOL.md) · [selection](../qualification/m5-qat-mixed-allocation/selection.json) · [receipt](../qualification/m5-qat-mixed-allocation/receipt.json) · [combined proxy receipt](../qualification/m5-qat-mixed-allocation/proxy-receipt.json) · [verifier](../qualification/m5-qat-mixed-allocation/verify_receipt.py)
