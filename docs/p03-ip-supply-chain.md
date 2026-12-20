# P03 — IP & supply-chain admission

Status: drafted 2026-12-19 (America/Chicago). Package P03, milestone M0,
task RUST-4, authorization `planning_only`, depends P01+P02 (both
drafted). Deliverable: IP register plus dependency allowlist.
Acceptance per backlog: no proprietary source reuse; unverified
materials excluded.

This document is an engineering admission register, not legal advice.
Patent and commercialization items are recorded as questions for
qualified legal review. Pins are those of P01/P02; evidence was read
2026-12-19 from the pinned checkouts used in E02/E03 and the
repository documents.

## Admission states

- **admitted** — may be used as a dependency or copied with the
  license text retained, at the recorded pin.
- **admitted-with-obligations** — may be used only while the listed
  obligations (NOTICE, attribution, pinning) are honored.
- **reference-only** — may be read, run for qualification, and cited;
  its code is not admitted into Computing until its transitive graph
  is audited in a follow-on admission.
- **excluded** — must not be copied, translated, derived from, or
  depended on. Unverified materials are excluded by default, per
  acceptance.

## IP register

| Material | Pin | SPDX / terms | Use / modify / distribute / commercial | Obligations | Admission |
|---|---|---|---|---|---|
| ZVD Technology_constructor (`Zavodiuk/Technology_constructor`) | HEAD `e2c2515`, LICENSE blob `acc5a3f3` | Proprietary ZVD-120D, all rights reserved; viewing for technical evaluation and benchmark verification only; legacy MIT exception for pre-September-2026 files with explicit MIT headers (which files qualify is unaudited, P01 C03) | No copying, modification, distribution, sublicensing, or commercial deployment without prior written commercial license | Clean-room discipline in P01; evaluation only, and only if the owner authorizes spending effort on it | **excluded** |
| Quintrit (`velurex-labs/quintrit`), esp. `quintrit-core` | `7069d80` | Apache-2.0 + NOTICE | Permitted, including commercial, under Apache-2.0 terms | Retain LICENSE and NOTICE; NOTICE attributes ggml/llama.cpp (MIT), BitNet/bitnet.cpp (MIT), Arm Optimized Routines (MIT OR Apache-2.0 WITH LLVM-exception, CUDA path), GPT-2 BPE mapping (MIT, test helpers); state changes; trademark use not granted | **admitted-with-obligations** for `quintrit-core` at pin; other crates reference-only until their graphs are audited (see below) |
| BitNet (`microsoft/BitNet`) | `0b341e5` | MIT, Copyright Microsoft Corporation | Permitted, including commercial, under MIT terms | Retain copyright and permission notice in copies/substantial portions | **admitted-with-obligations** as baseline/qualification material; no code copied into Computing so far |
| ggml fork inside BitNet (`3rdparty/llama.cpp`, `isHuangXin/llama.cpp` branch `release-bitnet-embedding-0.6b-270m`) | submodule `390c307` | MIT, Copyright the ggml authors; bundled `licenses/LICENSE-jsonhpp` (nlohmann/json, MIT) | Permitted under MIT terms | Retain notices, including bundled third-party license files | **admitted-with-obligations** as part of the E03 baseline; fork provenance (personal-account fork of llama.cpp) must be re-verified before any code reuse |
| BitNet-rs (`EffortlessMetrics/BitNet-rs`) | `5834852` | Inconsistent: LICENSE MIT/Microsoft, badge MIT OR Apache-2.0 | Unknown — terms cannot be relied on as stated | Resolve inconsistency with upstream first | **excluded** until resolved |
| Candle (`huggingface/candle`) | `e3e84bd` | MIT OR Apache-2.0 | Permitted under either license | Retain notices; transitive graph unaudited | **reference-only** |
| tract (`sonos/tract`) | `c120f04` | MIT OR Apache-2.0 | Permitted under either license | Retain notices; transitive graph unaudited | **reference-only** |
| mistral.rs (`EricLBuehler/mistral.rs`) | `3de766d` | MIT | Permitted under MIT | Retain notices; transitive graph unaudited | **reference-only** |
| T-MAC (`microsoft/T-MAC`) | `b7dd3dc` | MIT | Permitted under MIT | Retain notices; transitive graph unaudited | **reference-only** |
| llama.cpp (`ggml-org/llama.cpp`) | `3e09b63` | MIT + bundled `licenses/` | Permitted under MIT | Retain notices incl. bundled licenses; transitive graph unaudited | **reference-only** |
| oneDNN (`uxlfoundation/oneDNN`) | `18182d5` | Apache-2.0 | Permitted incl. commercial under Apache-2.0 | Retain LICENSE/NOTICE if present; transitive graph unaudited | **reference-only** |
| Computing itself | master `a8f4bbe` at drafting | No license granted; no `LICENSE`, no Cargo `license` field, `publish = false`; D08 open | No external reuse rights are granted by public visibility | Owner decision D08 required before any distribution posture | **not OSS** (P01 C13) |
| Gating (`smartresponsor/gating`) | `33757c6` | Per that repository | Governance reference only | — | **reference-only** |

No proprietary source has been reused: E01 was written independently,
E02/E03 ran upstream code from pinned checkouts outside this
repository, and the `qualification/` harnesses contain only our own
code plus symbol declarations, no copied upstream code.

## Transitive dependencies of what was actually used

### Computing crate

`computing-oracle` has zero external dependencies (`Cargo.toml`
`[dependencies]` is empty, `Cargo.lock` contains only itself). Nothing
to admit; keep it that way unless a dependency passes the allowlist
below.

### Quintrit `quintrit-core` (E02)

Direct dependency: `rayon` only. Locked graph at pin
(`rust/Cargo.lock` in the pinned checkout), licenses verified from the
crates' own `Cargo.toml` in the local registry cache:

| Crate | Version | SPDX | crates.io checksum (SHA-256) |
|---|---|---|---|
| rayon | 1.12.0 | MIT OR Apache-2.0 | `fb39b166781f92d482534ef4b4b1b2568f42613b53e5b6c160e24cfbfa30926d` |
| rayon-core | 1.13.0 | MIT OR Apache-2.0 | `22e18b0f0062d30d4230b2e85ff77fdfe4326feb054b9783a3460d8435c8ab91` |
| crossbeam-deque | 0.8.8 | MIT OR Apache-2.0 | `622f3fc73690be383c7214310406f28a90e6edeadc3cea882f9d71e495b9711a` |
| crossbeam-epoch | 0.9.21 | MIT OR Apache-2.0 | `dc74980687109a3b14c72fd458107bf0baa1da1a1a805e178d15501ba9b86d9d` |
| crossbeam-utils | 0.8.23 | MIT OR Apache-2.0 | `a31eee39dddec8330830986fcd7625edb5a24ec90ea038215273bbc3adb08ac6` |

Prototype admission supplement (2026-12-20): the independently generated
`prototype/Cargo.lock` matched all five recorded registry checksums above
and exposed the previously omitted transitive dependency `either`
1.19.0 (MIT OR Apache-2.0, repository rayon-rs/either; checksum
`0e9c71c2167ca323c882b99918929403426e2373ea17242ff5653e0d5e1058be`).
Its downloaded Cargo manifest and license declarations were checked.
Only the pinned core graph is included; no full workspace or model weights.
Keep the upstream LICENSE/NOTICE and dependency notices with any
distribution, and perform the outstanding advisory scan before release.
The prototype is not published as a binary or library release.

The full Quintrit workspace lockfile contains 124 packages (server,
Python bindings, tokenizers, CUDA helpers, etc.). Those are **not**
admitted: only the `quintrit-core` subgraph above was audited.
Adopting any other Quintrit crate requires auditing its subgraph the
same way; NOTICE section 5 itself points at `cargo about` /
`cargo license` over the locked set for binary distributions.

### BitNet / ggml fork (E03)

Built target was `ggml` from the submodule at `390c307`: C/C++ with no
fetched package dependencies in the E03 build configuration (OpenMP
off, tests/examples/server/tools off). In-tree third-party material
found: `licenses/LICENSE-jsonhpp` (nlohmann/json, MIT). The Python
side (`requirements.txt` delegating to llama.cpp requirement files)
was not used and is not admitted. The fork lives under a personal
account (`isHuangXin/llama.cpp`); its divergence from `ggml-org`
upstream was not audited beyond the I2_S kernels exercised in E03, so
code reuse from the fork — as opposed to baseline qualification —
needs a provenance diff first.

### Qualification harnesses

`qualification/e02-quintrit/` and `qualification/e03-bitnet/` are our
own code, outside the library crate, adding no dependency to it. They
link/path-depend on pinned upstream checkouts only when a human
reproduces a receipt.

## Model weights and formats

- No model weights are admitted. P01 C16 stands: model terms do not
  follow source licenses.
- BitNet model cards are hosted on Hugging Face
  (`microsoft/BitNet-b1.58-2B-4T`, embedding models, plus third-party
  1-bit models listed in the BitNet README). Their license fields
  could not be verified on 2026-12-19 (Hugging Face returned HTTP
  429), so every model is **unverified-excluded** until its card and
  any gated/access terms are read at a pinned revision. Quintrit's
  NOTICE states the same posture: model weights are their publishers'
  products under their own licenses, none included.
- Formats are not weights: GGUF layout and ggml tensor type ids
  (TQ1_0/TQ2_0/I2_S block layouts) are documented in MIT-licensed
  ggml/BitNet material and attributed in Quintrit's NOTICE.
  Implementing readers/writers for these layouts from the MIT sources
  is admitted-with-obligations (retain notices); that admission says
  nothing about any particular checkpoint stored in the format.
- Before any weight use: record model id, revision hash, license
  SPDX or custom terms, redistribution and commercial clauses,
  training-data provenance claims, and tokenizer/vocabulary terms, in
  this register. Custom or gated terms default to excluded pending
  owner + legal review.

## Dependency allowlist (future admissions)

A dependency may be admitted only if all of the following hold:

1. **SPDX allowlist**: MIT, Apache-2.0, BSD-2-Clause, BSD-3-Clause,
   ISC, Zlib, Unicode-DFS-2016, or a disjunction/conjunction composed
   solely of these (e.g. `MIT OR Apache-2.0`). Anything else —
   copyleft, source-available, custom, missing, or inconsistent
   license — is excluded pending owner + legal review.
2. **Pinned and hashed**: exact version and checksum in a committed
   lockfile (crates.io), or exact commit SHA for git sources. No
   floating branches, no unpinned git dependencies, no vendored code
   without its license files.
3. **Provenance**: source is the canonical upstream (crates.io /
   official repository), not a personal fork, unless the fork itself
   is the audited artifact (as with the BitNet ggml submodule, which
   is baseline-only).
4. **NOTICE retained**: upstream LICENSE/NOTICE files travel with any
   redistribution; obligations are recorded in this register at
   admission time.
5. **Transitive closure audited**: the full locked subgraph is listed
   with SPDX per crate, as done for `quintrit-core` above. A direct
   dependency whose closure is unaudited is reference-only.
6. **Supply-chain checks before merge**: lockfile diff reviewed,
   `cargo audit` / `cargo deny` (or equivalent) clean or waived in
   writing by the owner, no new build scripts / proc-macros /
   native-code crates without explicit note, MSRV/edition impact
   recorded.
7. **No proprietary or unverified material**: evaluation-only,
   source-visible-proprietary, license-inconsistent, and
   model-weight material stays excluded regardless of technical
   merit (ZVD, BitNet-rs, all checkpoints today).
8. **Admission is a document change**: adding a dependency updates
   this register in the same PR, with pin, SPDX, obligations, and
   admission state. Silence is not admission.

## Patent and commercialization questions for legal review

Questions only; no legal conclusion is drawn here.

1. Apache-2.0 (Quintrit, oneDNN) includes an express patent grant and
   retaliation clause; MIT (BitNet, ggml, T-MAC, llama.cpp,
   mistral.rs) does not. Does the adopt/extend scenario need the
   Apache-2.0 grant, and does contributing upstream change exposure?
2. Pentary/sparse prior art: ZVD claims an architecture; P01 C05
   found no permissive pentary implementation among inventoried
   candidates. What freedom-to-operate search (patents, literature)
   is required before designing pentary kernels, given clean-room
   discipline from proprietary source?
3. D08: Computing's own license posture (proprietary, permissive
   OSS, dual) and its compatibility with each adopt scenario —
   including whether Apache-2.0 NOTICE obligations and MIT notices
   are satisfied by the intended distribution form (source, binary,
   service).
4. Trademarks: BitNet, Microsoft, Falcon, LLaMA, Hugging Face, GGUF,
   GGML, Quintrit names may be used only nominatively; what naming
   constraints apply to a future crate/product?
5. Model weights: commercial use, redistribution, and derivative
   (fine-tune/quantize) rights per checkpoint, once cards are
   verifiable; training-data provenance risk for third-party 1-bit
   models.
6. Fork provenance: the BitNet ggml fork under a personal account —
   what diligence is needed before relying on or redistributing code
   whose chain of title differs from `ggml-org` upstream?
7. Contributor terms: if Computing accepts external contributions or
   contributes upstream (Quintrit/BitNet), are CLA/DCO terms needed
   under the D08 posture?
8. Export/compliance: any restrictions relevant to distributing
   cryptographic-adjacent or high-performance compute software in
   target jurisdictions — expected none, confirm.

## Consequence for the backlog

P03 drafted: IP register and allowlist above; C15 is settled for the
audited subgraphs, C16 remains open per-model. Next planning package
by dependency is P04 product boundary (depends P00 only), with P05
canon crosswalk and P06 Rust conventions behind it; E04
adopt/extend/build/stop still requires the remaining E02/E03 scope
and an owner decision. Owner inputs that unblock legal review: D08
posture, ZVD relationship (P01 questions), and whether model-weight
verification should be attempted now or deferred to the model lane.

### Bounded BitNet integration supplement (2026-12-20)

Owner GO extends the existing qualification-linked use to the research
prototype only. The native worker is built from our own bridge and
dynamically links the exact E03 BitNet/ggml pinned build. No foreign
source copied, modified or translated; no upstream source vendored.
The separately linked code stays outside the Rust numerical crate.
The fork provenance/chain-of-title review remains required before
source reuse or distribution; MIT notices must accompany distribution.
No additional registry dependency or model material is admitted.
