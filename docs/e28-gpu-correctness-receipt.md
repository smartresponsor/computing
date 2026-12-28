# E28 local GPU correctness receipt — bounded correctness and host-safety qualification

2026-12-27 UTC. Host alias Gold, Ubuntu HP Spectre, GTX 1650 Max-Q SM
7.5 (PCI 0000:01:00.0), 4 GiB, NVIDIA driver 620.73.04, CUDA UMD 13.5.
Execution owner GO OD-2026-12-26-E28 and subsequent separate bounded grants.
The exact Rust loader and supervisor qualification branches are PR #32
and #33; native role execution uses separately pinned ELFs and a fixed
per-campaign fixture registry. Source and evidence links below are
qualification-only: no production or model-quality claim.

## Verdicts

| Question | Verdict | Evidence |
| --- | --- | --- |
| Registered numerical exactness | PASS | Stage 1 23/23 incl. two no-launch; Stage 2 122/122 distinct ×3; metamorphic 30/30 ×3 and 54/54 actual-output relations; Stage 3 16/16 ×3. |
| Repeatability and cleanup | PASS for verified successful runs | Three bit-identical repeats on Stage 2, metamorphic and Stage 3; cleanup and idle return verified by native role gates and client custody. |
| Host safety | PASS for the final credited bounded scopes only | All 504 native raw cases independently audited; every credited output, guard, cleanup, sensor hash, supervisor hash and before/after kernel window verified. Earlier failed/unadmitted configurations retained, not credited. |
| Overall E28 | PASS — bounded registered qualification | Exactness, repeatability/cleanup and credited-window host-safety evidence pass on Gold for exact recorded artifacts and scopes, not failed historical configurations. Separate idle-journal export timed out; original coordinator idle-return acceptance remains verified, independent streak count UNKNOWN. E29/E30 still separate HOLD. |

525 credited real GPU compute runs; 21 + 366 + 90 + 48. The two
Stage 1 no-launch cases are offline contract proof, not GPU compute.
Absolute exact output comparison (signed INT8 X, ternary/pentary W,
i64 accumulator): no tolerance, no silent fallback. Accumulation bound
for these shapes is at most 256×K per output for pentary; maximum K=6912
gives 1,769,472, below both signed i32 and i64 limits. Canonical packed
tails, invalid codes/shapes, device budget and backend faults have
separate offline mock/CPU tests; no unobserved GPU execution is claimed.

## Evidence index

- [Stage 1 raw custody digest receipt](../qualification/e28-external-supervisor/README.md#stage-1--all-21-gpu-compute-cases-and-two-offline-no-launch-contracts-pass-2026-12-27-utc).
- [Stage 2 registered matrix](../qualification/e28-external-supervisor/fixtures/e28-stage2-matrix-receipt.json), SHA256 `4f31de7ecb9479e9e6c109afbea3f9c415cd7b5d5736324a56c447f8c842aea5`.
- [Stage 2 standalone metamorphic](../qualification/e28-external-supervisor/fixtures/e28-metamorphic-receipt.json), SHA256 `7f33b0263ff523353caa60156d7695336181ba393d398a8a949426f1d48a6c26`.
- [Stage 3 model-shaped](../qualification/e28-external-supervisor/fixtures/e28-stage3-receipt.json), SHA256 `f7e5ac7296652a23c8fa3396d29922ef249032b7e97046a8895461ee5fdedac7`.

Protected coordinator raw files remain local; indexes preserve numerical
and log hashes, fixture identity, repeat and cleanup. Native receipts
through Stage 3 were independently compared with CPU output, including
C and Rust reference equality on all 16 model-shaped cases.

## Confirmed runtime bounds and limitations

Campaign scopes at most 30 minutes; no more than 64 admitted cases per
scope; per-job policy/role deadline unchanged. Host thermal hard stop
strictly below 75°C, relative rise below 10°C, raw observation gaps at
most 200ms, declared device allocation cap 64 MiB, no compute without
AC, exact boot/journal continuity and bounded role cleanup. Earlier
cooler admission thresholds and later owner-approved 67°C external
preflight / 69°C internal baseline were applied according to recorded
campaign profile, not retrospectively. In-run power must not exceed
baseline power limit and measured VRAM no more than baseline +1024 MiB.
No automatic retry of an admitted failure; grants exhausted/consumed.
Intermediate failed scopes and unadmitted remainder are not counted.
Earlier Stage 1 observed maxima documented separately (67.84°C, 67 MiB
across earlier receipts, 19.42 W, 166.304ms policy gap). Aggregate raw maxima and protected custody audit below. No E29/E30 authorization follows from this receipt.

## Independent read-only protected evidence audit

Owner export 2026-12-28 UTC: [raw audit summary](../qualification/e28-external-supervisor/fixtures/e28-raw-host-safety-audit.json),
SHA256 `21a982437545e66b45ffc0670edab22faf6cf0613ed091d65df3c89a0c81951b`.
All 504 native Stage 2/metamorphic/Stage 3 cases verified against protected
ledger terminal, actual output, numeric receipt, raw sensor digest,
supervisor digest, and before/after kernel windows. The independent
audit did not run the GPU or change runtime.

| Cohort | Verified | Raw samples | Max temp °C | Max W | Max VRAM MiB | Max raw gap ms | Max supervised elapsed ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Stage 2 matrix | 366/366 | 16,288 | 74.75 | 20.69 | 67 | 185 | 2310 |
| Metamorphic | 90/90 | 3,757 | 69.66 | 20.08 | 67 | 183 | 2102 |
| Stage 3 | 48/48 | 2,777 | 70.31 | 21.24 | 73 | 185 | 2865 |

These recorded maxima are not comparative benchmarks. The Stage 2
thermal margin was only 0.25°C below the hard stop; E29 needs bounded
short workloads, positive cooling and separate owner authorization.
Three admitted but uncredited historical attempts remain in the audit
(the first final-idle fault and the two pre-worker baseline/stable-idle
stops). Their missing verified terminals are not converted to PASS.
Independent bulk journal export of historical stable-idle streaks
timed out; a count of zero in the audit is UNKNOWN, not a claim that
no successful streaks occurred. The coordinator verified idle return
before issuing each credited receipt; preserve the underlying raw data.
Host safety qualifies only the recorded successful, bounded windows,
not sustained operation, older failed configurations, a cluster or
production. E29 is the next separately approved research package.
