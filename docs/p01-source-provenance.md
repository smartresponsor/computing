# P01 — Source audit & provenance

Status: drafted 2026-12-19 (America/Chicago). Package P01, milestone M0,
task RUST-2, authorization `planning_only`. Deliverable: source dossier
plus claim register. Acceptance per backlog: reproducible references;
GOPS unverified; license not OSS.

This document records where Computing's premises come from, what kind of
evidence each one rests on, and what rights attach to the sources. It
copies no proprietary code or text beyond short attributed quotations of
license terms and headline claims. Nothing here is a performance claim
by Computing.

## Method and search log

Sources: this repository's documents (`research.md`, `governance.md`,
`qualification.md`, `architecture.md`, `roadmap.md`, `backlog.json`,
`p02-competitive-inventory.md`, `e02-quintrit-qualification.md`,
`e03-bitnet-baseline.md`, `owner-decisions.md`), the public GitHub
repository named in `research.md`, read sequentially via the GitHub
connector on 2026-12-19, and one web search the same day:
`ZVD-120D Zavodiuk pentary Technology_constructor GOPS`.

The web search returned the ZVD repository itself, its benchmark
workflow file, and the author's own social-media posts announcing the
13.12 release. No independent reproduction, review, or third-party
benchmark of ZVD was found in that search. That is absence of evidence
in one search on one date, not proof that none exists.

## Source dossier: ZVD Technology_constructor

### What is publicly visible

- Repository: `Zavodiuk/Technology_constructor` on GitHub, public,
  actively developed. Default-branch HEAD when read on 2026-12-19:
  `e2c2515fd592ef01a21623fcb8c7c83ac48fa967` (commit dated
  2026-12-19). The repository changes frequently; any reference to it
  must carry a commit or blob hash to be reproducible.
- The README at that HEAD (blob
  `b7963e9f6e84251eb177becc48eb14b758614f86`) titles the work
  "ZVD-120D (Contour 13.12) — Zero-LUT Pentary Compute, Storage &
  Spherical Routing Architecture", names Vladimir Zavodiuk as
  root-architect, and describes modules including a matrix accelerator
  (`13.12_zvd_120_accelerator.hpp`) with pentary weights, sparse
  zero-block skipping, AVX-512/AVX2 kernels and OpenMP.
- A `LICENSE` file exists at that HEAD (blob
  `acc5a3f395acc3d9c5d8308c3f8291c71e13575a`): "PROPRIETARY SOFTWARE
  LICENSE — ZVD-120D ARCHITECTURE", copyright Vladimir Zavodiuk, all
  rights reserved. In substance: source, algorithms, formulations,
  headers and benchmarks from September 2026 onward, including the
  13.11/13.12 lines, are proprietary; viewing on GitHub is permitted
  for technical evaluation and benchmark verification; copying,
  modifying, distributing, sublicensing or commercial deployment
  without a prior written commercial license is prohibited. A legacy
  exception keeps pre-September-2026 files that explicitly carry an
  MIT header under MIT for those historical versions only.
- Code search in the repository for "rights reserved" returned 307
  matches on 2026-12-19, consistent with a proprietary posture across
  the tree, not only in `LICENSE`.

Conclusion: ZVD is source-visible proprietary software, not OSS.
Source availability confers no permission to copy, translate, or
derive. This matches `research.md` and `AGENTS.md` ("Never copy or
translate proprietary source code") and is now verified against the
current `LICENSE` blob rather than only the 2026-12-17 discovery.

### Claims ZVD makes, and their status here

`research.md` (discovery 2026-12-17) records the claim as then stated:
">200 GOPS one core and 400 GOPS two cores/four threads, not
reproduced", audited against blobs
`13.12_zvd_120_honest_bench.cpp`
`f78ba849d4213a1b58a80239429192199c4682fb`,
`13.12_zvd_120_accelerator.hpp`
`62998758992f09e2f6505a3a1bb85bc5442561bb`, and workflow
`.github/workflows/zvd_120_honest_bench.yml`
`335f3430b7904875c66fd1b0522a111fc654cc08`. The audit notes: synthetic
~80% zero weights and activations, packed base-5 and sparse
bitmap/nonzero codes, dense-equivalent GOPS distinct from executed
operations, an executed denominator using activation sparsity although
the kernel iterates nonzero weights, 1-thread/multi-thread matching
that is not an independent oracle, and a 1-thread run not necessarily
pinned to a physical core.

Those three files have since changed. At HEAD `e2c2515` on 2026-12-19
their blobs are `390cf35fd48ec97f5cd244bc740985656f1b1047` (bench),
`b702af666386ac2a42faddeb6a59c7028187322a` (accelerator) and
`066cdd2a44d19611950fafc9ed1be1749bb3301c` (workflow). The current
README headline table separates "Eff" (dense-equivalent) from "Exec"
GOPS and reports, for example, GEMM 256x960 at 60% sparse on a
4-vCPU AMD EPYC 9V74 cloud runner as Eff 197.05/400.26 GOPS and Exec
78.87/160.10 GOPS (1T/4T), and an 80%-sparse profile as Eff
360.37/725.67, Exec 72.07/145.13. These are upstream claims on cloud
runners with synthetic sparsity, quoted here only to register them.

Status in Computing: **unverified**. We have not run ZVD code, and
under its license we may evaluate but not copy or derive. The GOPS
figures — old or current, Eff or Exec — are not Computing evidence
and must not be cited as achievable targets. What would verify them:
an independent run under the evaluation terms, on named hardware,
with corrected dense/executed counting, packing overheads, real
tensors, an independent exactness oracle and baseline comparisons, as
`research.md` already requires. Whether to do even that is an owner
decision (see questions below), because evaluation still consumes
the project's scarcest resource on a proprietary premise.

### What ZVD is to this project

Trigger and hypothesis source only. The transferable content is
public mathematics, not ZVD's expression of it: five-level weights
{-2,-1,0,1,2}, base-5 packing (5^3 = 125 states per byte), sparse
representations, and the question whether they beat ternary on older
CPUs. Computing's own contracts (`architecture.md`, E01 oracle) were
written independently from those mathematical facts and from
permissive upstreams. Any future pentary or sparse kernel must be
designed from the contracts and public literature, with this dossier
as the provenance record, not from ZVD source.

## Claim register

Types: **public fact** (checkable in a cited public source),
**measured** (produced by Computing in E01/E02/E03 receipts),
**hypothesis** (owner/project conjecture to test), **unverified
claim** (asserted by a third party, not reproduced), **target**
(owner-set threshold, not a result).

| ID | Claim | Type | Source / evidence | Status | What verifies or settles it |
|---|---|---|---|---|---|
| C01 | ZVD exceeds 200 GOPS one core / 400 GOPS two cores | unverified claim | `research.md` audit of 2026-12-17 blobs; current README Eff/Exec table at `e2c2515` | **Unverified**; dense-equivalent vs executed counting disputed in audit | Independent evaluation run with corrected counting, real tensors, oracle, baselines; owner decision to spend effort on it |
| C02 | ZVD source is proprietary, all rights reserved; evaluation only | public fact | `LICENSE` blob `acc5a3f3` at `e2c2515`; 307 "rights reserved" matches | Verified 2026-12-19 | Re-check at any future pin; written license would change it |
| C03 | Pre-September-2026 ZVD files with explicit MIT headers remain MIT | public fact (license text) | `LICENSE` legacy exception | Verified as text; which files qualify is unaudited | File-by-file header audit — only if owner wants that material, which current policy does not |
| C04 | Ternary packs 5 weights/byte (3^5=243), pentary 3 weights/byte (5^3=125) | public fact (arithmetic) | `architecture.md`; E01 codec exhaustive tests | Verified; implemented in E01 | Nothing further |
| C05 | No inventoried candidate documents pentary {-2..2} weights | public fact (bounded) | P02 inventory, nine candidates at pins, 2026-12-19 | Verified within that inventory; not proof of global absence | Wider search (crates, patents, literature) in P03/follow-on; ZVD itself is pentary but proprietary (C02) |
| C06 | Lab hosts are dual E5-2680 v4 (AVX2) and dual Gold 6130 (AVX512F/BW, no VNNI/VBMI/AMX) | hypothesis | `qualification.md`: "actual configuration unverified" | **Unverified**; no CPUID evidence in repo | Owner provides host access or CPUID dumps; until then lab claims are BLOCKED, not PASS |
| C07 | Quintrit is exact ternary×int8 on wide paths; AVX2 is its only vector path on lab CPUs | measured | E02 receipt, pin `7069d80`, vs E01 oracle | Verified on AMD EPYC VM; lab-CPU part follows from ISA flags, not lab run | Run on real Gold 6130 / E5-2680 v4 (needs C06) |
| C08 | BitNet I2_S is exact and has true batched AVX2 GEMM without VNNI | measured | E03 receipt, pin `0b341e5`, vs E01 oracle | Verified on VM in AVX2-only and native builds | Lab run (needs C06); TL2/repack paths unqualified |
| C09 | Adopt/extend is the default for ternary; build only for measured gaps | hypothesis (now evidence-backed) | P02 conclusion, strengthened by E02/E03 | Working hypothesis; E04 decision still pending | E04 go/no-go after remaining E02/E03 scope |
| C10 | Pentary and/or adaptive sparse can beat ternary baseline at equivalent quality on lab CPUs | hypothesis | Project premise from ZVD trigger + `architecture.md` | **Untested**; no pentary model, kernel, or quality data | Calibrated pentary model lane + kernel + quality gate; the riskiest premise in the project |
| C11 | Value bar: ≥1.5x, or meaningful memory/energy advantage, at ≤1% quality degradation; 30% energy stretch | target | `qualification.md`, roadmap E26 acceptance | Owner-proposed thresholds, not results; quality metric not yet preregistered | Owner approves metric/dataset; measured comparison vs E03 baseline on lab hardware |
| C12 | Dense-equivalent ops = 2*B*K*M; never conflate with executed ops or hardware GOPS | public fact (definition adopted) | `qualification.md` metric definitions | Adopted as project counting rule | Apply in every receipt; audit any external GOPS figure against it (see C01) |
| C13 | Computing has no OSS license; no license decision yet | public fact | No `LICENSE` file; `Cargo.toml` has no license field, `publish = false`; D08 open in backlog | Verified 2026-12-19; **license not OSS** | Owner decision D08; until then no external reuse rights are granted |
| C14 | Rust profile PAQ-12 is not qualified; no Rust PASS | public fact | `governance.md`; gating checked at `33757c6` in OD-2026-12-19-E01 | Verified; native fmt/clippy/tests are evidence, not canon admission | Canon/Gating qualification process, outside this repo |
| C15 | Quintrit/BitNet and other P02 candidates are permissively licensed at their pins | public fact (repo files) | P02 matrix license column | Verified at pins for repo-level license; transitive deps and model terms unaudited | P03 IP & supply-chain admission |
| C16 | Model/checkpoint terms follow source licenses | hypothesis — assumed false | `research.md`: "Verify model terms separately" | Open; no model admitted yet | P03, per-model terms before any model use |

## Source hashes for P03

Pins already used, so P03 can audit exactly what was read or run.
Commit SHAs are the reproducible reference; blob SHAs are given where
the file itself is the evidence.

| Source | Pin / hash | License at pin | Used in |
|---|---|---|---|
| ZVD Technology_constructor | HEAD `e2c2515fd592ef01a21623fcb8c7c83ac48fa967` (2026-12-19); README blob `b7963e9f6e84251eb177becc48eb14b758614f86`; LICENSE blob `acc5a3f395acc3d9c5d8308c3f8291c71e13575a` | Proprietary, all rights reserved (legacy MIT exception, C03) | Trigger/hypothesis only; not run, not copied |
| ZVD files audited 2026-12-17 | bench `f78ba849…`, accelerator `62998758…`, workflow `335f3430…` (full hashes in `research.md`); superseded at current HEAD by `390cf35f…`, `b702af66…`, `066cdd2a…` | Proprietary | C01 audit trail |
| Quintrit `velurex-labs/quintrit` | `7069d80c91de34178204a7baf1ee915bff62ef1c` | Apache-2.0 + NOTICE | E02 qualification |
| BitNet `microsoft/BitNet` | `0b341e582afbf9e1011f24744b554c96a3477eb5`; ggml fork submodule `390c307752ab78fd8189f359d6954c9ba1be74af` | MIT | E03 baseline |
| Candle `huggingface/candle` | `e3e84bdddd7166561f862054a54a82fa49bde1b8` | MIT OR Apache-2.0 | P02 |
| tract `sonos/tract` | `c120f04854c60ea282a9a8f48008011e276e1487` | MIT OR Apache-2.0 | P02 |
| mistral.rs `EricLBuehler/mistral.rs` | `3de766de0d2742f8362eef532d76f2be354bf9aa` | MIT | P02 |
| BitNet-rs `EffortlessMetrics/BitNet-rs` | `5834852fdb0ffb8f41ab85edbc25e232c104bcf9` | Inconsistent (LICENSE MIT/Microsoft, badge MIT OR Apache-2.0) | P02; do not adopt |
| T-MAC `microsoft/T-MAC` | `b7dd3dc51e69f7ebf25d6c1176f8824b2266eced` | MIT | P02 |
| llama.cpp `ggml-org/llama.cpp` | `3e09b6332076c062356d4fd3201247cb2d2b8d7d` | MIT (+ bundled `licenses/`) | P02 |
| oneDNN `uxlfoundation/oneDNN` | `18182d5cacb8235e8e98c36f5fe1b7ca23e4e59a` | Apache-2.0 | P02 |
| Gating `smartresponsor/gating` | `33757c64f41134917aaab95c16d6f55814004d31` | Per that repo | Governance check in OD-2026-12-19-E01 |

No ZVD source hash beyond the public blobs above is recorded, because
no ZVD code was taken into this project; there is nothing to hash on
our side. If that ever changes, it requires a written license first
and a new entry here.

## Rights, boundaries, clean-room rules

- **May use**, subject to P03 admission: permissive upstreams at
  pinned commits (Apache-2.0/MIT above), honoring NOTICE obligations
  (Quintrit's NOTICE attributes ggml/llama.cpp-derived material);
  public mathematics and literature; our own E01 oracle and receipts.
- **May not use**: ZVD code, headers, benchmarks, or text beyond
  short attributed quotation; no translation or derivative design
  from ZVD source; no BitNet-rs until its license inconsistency
  resolves; no model weights until model terms are verified (C16).
- **Clean-room discipline**: kernel/format design starts from
  `architecture.md` contracts, the E01 oracle, and admitted permissive
  sources. Anyone who reads ZVD source for evaluation records that
  fact here and does not author the corresponding Computing kernel
  from that reading. Evaluation runs of ZVD, if the owner ever
  authorizes one, produce numbers and a receipt, never code.
- **Computing's own license**: none granted. The repository is
  public and source-visible, which — exactly as with ZVD — confers no
  reuse rights. D08 remains the owner's decision; `publish = false`
  stays until then.

## Questions for the owner

1. ZVD evaluation: spend effort independently evaluating ZVD under
   its evaluation terms to settle C01, or leave GOPS unverified
   permanently and judge pentary/sparse only by our own measurements?
2. Any relationship or written permission regarding ZVD the project
   should record, or is it purely a public trigger?
3. Lab hosts (C06): access or CPUID/configuration evidence for the
   R730xd/R740xd candidates, without which lab claims stay BLOCKED.
4. License D08 (C13): intended posture for Computing — proprietary,
   permissive OSS, or dual — and timing relative to any upstream
   contribution.
5. Quality metric for C11: which dataset/metric the ≤1% degradation
   bar applies to, to preregister before experiments.

## Consequence for the backlog

P01 and P02 are now both drafted, so P03 (IP & supply-chain
admission, depends P01+P02) is unblocked. P03 inherits: the pin table
above, C15/C16 as its open items, BitNet-rs license inconsistency,
Quintrit NOTICE obligations, and the rule that unverified materials
(ZVD included) are excluded from admission.
