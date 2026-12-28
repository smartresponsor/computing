# P11/E22 R730 readiness and Muse documentation review

2026-12-28 UTC. **Preparation only. R730 remains BLOCKED, not qualified.**

## Documentary reconciliation

Reviewed the two-file patch of merged [PR #35](https://github.com/smartresponsor/computing/pull/35), head 0f60cd406acfd0706731375526fb92adce054be9, merge 028fcb1cb04759251522e8bc70823d284a15c8b5 on canonical master. Accept as a correct historical owner record: on Dec 27 hardware was reportedly checked, iDRAC disabled, OS awaited pending purchases. Not direct P11 evidence; no specific CPU/DIMM/ISA/topology inference. The E28 Stage 1 authorization and then-available evidence must remain historically intact. Later registered E28/E29 measures and E30/model-first design are separately documented; do not rewrite the original confirmation to claim broad live approval. No R730 authorization follows from PR #35.

Current research draft PR #33 was confirmed remotely at dde26b10df88a5c5d74ab48003b91b34829ac67e. It is based on older 8fa5b455f13fb40852f86e505afbcced3726e6cc; PR #35 merge object was not present in the inspected Gold checkout. Repo Facade fetch rejected with GIT_NAMESPACE_PROTECTION_REQUIRED. This review references the exact canonical documentation rather than silently transplanting the historical patch or bypassing protection. Before any master merge, reconcile both histories through the approved Git workflow. No master writes or PR merge now.

Reviewed [P11 host plan](../../docs/p11-lab-hardware-plan.md), [P09](../../docs/p09-benchmark-protocol.md), [P10](../../docs/p10-oracle-verification-plan.md), [registered E22 draft](README.md). Accept existing P11 claimed-vs-verified, ISA, inventory, permission and evidence rules, with one addition: the portable E22 inventory below records a bounded unprivileged snapshot consistently. P09's synthetic numerical protocol is not interchangeable with the E22 real-model preregistration; its provenance, phase accounting, matched inputs and P10 exactness/verdict discipline still apply. No synthetic rerun simply to populate a table.

## R730 preparation gates

| Gate | Current state | Evidence needed |
|---|---|---|
| G0 identify and authorize | BLOCKED | Owner confirms actual server alias, OS installed, access route and a read-only P11 scope; use existing authorized connector or SSH, no passwords/keys in chat. Do not assume another connected Linux machine is R730. |
| G1 nonroot host inventory | Prepared, not collected | Run collector once on verified target after separate owner GO. DMI model corroboration, OS/kernel, affinity, observed flags, topology, NUMA, memory, disk, toolchain, idle/thermal and meter readability. |
| G2 missing hardware facts | Pending | DIMM speed/count/channel/ECC, physical disk health, actual available thermal and meter facts. Record unavailable instead of escalating. Owner may authorize separately scoped read-only privileged inventory if needed; do not touch RAID/firmware/BIOS. |
| G3 comparable model/engine | Prepared pins; pending server | Exact pinned GGUF model, source/toolchain/flags and verified binary/library digests. Choose strongest compatible upstream CPU reference, not a weaker strawman. Tokenize fixed prompts and record IDs before timing; candidate unavailable => reference-only and STOP. |
| G4 bounded benchmark | HOLD | Only after prerequisites and a fresh explicit host/scope/time GO, with E22 matrix and conservative resource/cleanup limits. 2h/48 timed rows max; B=4 means separate independent sequences, not token batch. No GPU. |
| G5 decision | HOLD | Same-quality paired throughput/TTFT, RSS, and actual metered energy if available. Missing measurement does not equal PASS. Compare same host, not device advantage inferred from old Gold numbers. See decision plan. |

## Collection handoff

`collect_host.py` is a local, nonroot, read-only inventory helper; it does not establish remote access, grant permissions, install software, launch load, or run the model. It refuses non-Dell PowerEdge R730/R730xd DMI, unknown identity, root execution, or missing explicit alias/owner-scope reference. DMI is only corroboration, not proof of remote identity. Run it **only on the owner-verified target**, under the named read-only scope; output is JSON to stdout, store it privately and assess manually. A status of CAPTURED_NOT_QUALIFIED never qualifies it, even when all checks return data. The collector's exact raw observations are bounded, missing sources explicit, no serial/IP, no unfiltered kernel command line, no credentials. DIMM and physical disk health are left explicitly unavailable pending separately approved evidence. Sensor readings alone are not temperature safety limits. No energy estimate is made from RAPL availability.

After review, produce P11 Markdown and JSON inventory in `docs/lab/<alias>-inventory-<date>.md` plus companion receipt, recording the actual owner GO, bare-metal confirmation, exact hardware and missing facts, scope, and date. The owner decides toolchain route and whether privileged inventory is necessary. Avoid posting private host credentials, identifiers or raw access information. No R730 evidence yet. Gold preparation remains offline.
