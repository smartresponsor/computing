# Research publication checkpoint — 28 December 2026 UTC

Status: internal research note. **Write a reproducible technical report now,
but do not claim first invention, state of the art, product readiness,
or submit a paper without owner review.** No new experiment authorized.
Targeted related-work search, not an exhaustive systematic review
or patent clearance. Baseline 19877e977c2874160cdda45b0949f8c319457cfe.
[Evidence index](../qualification/research-publication/evidence-index.json).

## Research question

How far can a fixed, symmetric five-level scalar alphabet recover
model quality after converting an existing small pretrained LLM,
under a tightly constrained CPU adaptation budget, compared with
three and sixteen levels? When are numerical storage advantages
realized by a physical execution engine, and when do they disappear
because of metadata, kernel, or quality costs?

Our combination of exact integer checks, matched post-training
stages, changeable-code QAT within memory limits, and sensitivity
allocation at equal storage is an empirical case study. Negative
findings matter. The alphabet, QAT, distillation, scale optimization,
mixed precision and recomputation are all established ideas.

## Primary literature

| Source | Relation to our work |
|---|---|
| Ma et al. 2024 [The Era of 1-bit LLMs](https://arxiv.org/abs/2402.17764); 2025 [BitNet b1.58 2B4T Technical Report](https://arxiv.org/abs/2504.12285) | Native ternary training is established. Trained BitNet cannot be compared directly to naive post-training SmolLM2 conversion; no general ternary inferiority claim. |
| Wang et al. 2025 [Bitnet.cpp](https://arxiv.org/abs/2502.11880) | Native packing, lookup and scaled integer kernels exist. Our real-operator parity is a bounded systems check, not the first ternary kernel. |
| Dettmers & Zettlemoyer, ICML 2023 [The Case for 4-bit Precision](https://proceedings.mlr.press/v202/dettmers23a.html) | Strong 4-bit inference reference at fixed total model bits. Equal parameter count is not equal byte budget. |
| Liu et al., NeurIPS 2025 [ParetoQ](https://proceedings.neurips.cc/paper_files/paper/2025/hash/83b17fb3369b1effa97ca5409526b02e-Abstract-Conference.html) | Matched 1, ternary, 2, 3, 4 bit comparison. Low-bit adaptation changes learned representations; their training budgets and scale differ enormously. Five-state scalar alphabet not an explicitly stated arm. |
| Frantar et al. [GPTQ](https://arxiv.org/abs/2210.17323); Lin et al. [AWQ](https://arxiv.org/abs/2306.00978) | Strong conventional PTQ; activation-dependent saliency and scaling established. Our diagonal MSE is not GPTQ or AWQ. |
| Egiazarian et al., ICML 2024 [AQLM](https://proceedings.mlr.press/v235/egiazarian24a.html); Tseng et al. [QuIP#](https://arxiv.org/abs/2402.04396) | Sub-three-bit additive and lattice/vector codebooks are established competition. Scalar alphabets are only one point on the frontier. |
| Du et al., ACL 2024 [BitDistiller](https://aclanthology.org/2024.acl-long.7/); Chen et al. [EfficientQAT](https://arxiv.org/abs/2407.11062) | QAT + teacher distillation and end-to-end quantization parameter training already exist. |
| Xu et al. [QA-LoRA](https://arxiv.org/abs/2309.14717); Jeon et al. [L4Q](https://arxiv.org/abs/2402.04902) | Low-rank QAT and integrated quantized export prior art. Our folded rank8 STE is an independent implementation, not first. |
| Xu et al., IEEE/ACM TASLP 2021 [Mixed Precision Low-bit Quantization of Neural Network Language Models](https://arxiv.org/abs/2112.11438), DOI 10.1109/TASLP.2021.3129357 | Layer substitution and sensitivity allocation on speech-recognition LMs predates our block ranking. |
| Lee & Song, NeurIPS 2025 [Q-Palette](https://proceedings.neurips.cc/paper_files/paper/2025/hash/10df8641edc837ca49360d5fb1d182f0-Abstract-Conference.html) | Fractional-bit quantizers, mixed allocation, native kernels. Direct comparator for finer allocation and actual speed. |
| Misra et al., 2026 preprint [MixQuant](https://arxiv.org/abs/2607.23047) | Cross-layer dependencies can alter sensitivity rankings, so one-layer swaps are only a proxy. |
| Chen et al., 2016 [Training Deep Nets with Sublinear Memory Cost](https://arxiv.org/abs/1604.06174) | Recomputation trades compute for memory. Our layer STE and checkpointing implement an established principle. |
| Chen et al., ICML 2026 [Scaling Law for Quantization-Aware Training](https://proceedings.mlr.press/v306/chen26gl.html) | Model size, tokens, granularity affect QAT scaling; one small model and tiny budget cannot establish universal law. |
| Nguyen et al., IEEE TCSVT 2022 [A 1Mb mixed-precision quantized encoder](https://arxiv.org/abs/2501.05097), DOI 10.1109/TCSVT.2022.3145024 | Earlier quinary/ternary weights and scale adjustment in image tasks; five balanced states not a novel ML technique. |

### Especially close independent work (not confirmed peer-reviewed)

1. Zorko, *PentaNet: Native Pentanary Quantization for Large Language
   Models*, [technical report and artifacts](https://huggingface.co/Kyworn/pentanet-124m/tree/6011c42ccbb4e4af16f0a7fe3869b6794ce639dd).
   HF metadata: created 2026-03-27, MIT, revision
   6011c42ccbb4e4af16f0a7fe3869b6794ce639dd. Author reports native
   124M GPT-2-style training on WikiText-103, three seeds, validation
   PPL mean 180.32 vs 192.63 for ternary. Independently read six
   posted result JSONs: ternary final PPL 194.158, 187.769, 195.967;
   pentanary 183.305, 178.990, 178.676. Arithmetic means agree with
   the report. This verifies log consistency, not peer review or
   reproduction. Native training differs from our adapting the same
   pretrained model, and same parameter count is not byte parity.
2. dharun2049, *MAE (Magnitude-Adaptive Encoding)*,
   [PQ5 Qwen3-0.6B](https://huggingface.co/dharun2049/MAE/tree/51e69f8379da969d88c572a72a87ace7db6a3249).
   Created 2026-09-15, Apache-2.0, revision
   51e69f8379da969d88c572a72a87ace7db6a3249. Five states with adaptive
   outer magnitude, FP16 group scale, denser seven-bit/three-symbol
   packing. Author reports ~2.458 bits/weight including scale and
   float-dequantized reference inference, no native fused kernel.
   Close practical storage comparator; not independently evaluated.
3. [Kaleaon/Pentary](https://github.com/Kaleaon/Pentary) public
   research project explores same signed alphabet and proposed
   hardware. Simulated/calculated claims not verified here;
   not a peer-reviewed production benchmark.

These precedents alone rule out "first pentary LLM." They do not
invalidate a reproducible study of budget-limited adaptation
and actual deployment trade-offs.

## Our evidence available for writing

- E28: 525 credited actual GPU compute runs, registered synthetic
  or model-shaped scopes; 2 no-launch contracts. Protected raw audit
  504 native cases, separate Stage1 evidence. E29: 48 cold/warm pairs,
  96 actual launches, protected raw audit 48/48. Mathematical
  correctness and bounded execution, not LLM quality.
- Real BitNet 2B4T CPU smoke and FFN parity on actual B=6/B=1
  inputs: all tested FP32 outputs exact. Existing Quintrit CPU
  path slower on Gold. Real B=1 GPU 3 pairs/6 launches, 41,472
  integer values and reconstructed FP32 values bit-identical.
  GPU median warm integer API 2.123ms versus full CPU operator
  0.576ms (different scope, no speed win). Separate protected raw
  audit not repeated for this small pilot; no model graph replacement.
- Same SmolLM2-135M parent, 210 linear matrices, 106,168,320
  quantized weights: naive PTQ severe quality loss at three and
  five levels. Matched WikiText 4,080 test tokens: original top1
  40.17%, ternary 0.147%, pentary 2.794%.
- Separate train-split activation-aware calibration, new 2,040
  validation tokens: original 38.82%, calibrated ternary 0.245%,
  pentary 20.147%, INT4 36.520%. Pentary improves substantially
  but remains far below ordinary INT4.
- Fixed-code scale distillation (16 steps/1,024 targets per arm,
  2,040 fresh test positions): 3/3 training, 7/7 eval; improves
  ternary/pentary but degrades INT4 under same schedule. Retain
  its best calibrated checkpoint as control.
- Code-changing rank8 QAT: first RAM stop and second transport
  timeout retained; recomputed STE and segmented AdamW tests
  passed; V3 18/18 segments, 72 steps, 2,224,840 changed integer
  codes, peak 1,702,844 KiB RSS. Same 24 steps/1,536 training
  targets per arm; no residual adapters. Fresh TinyStories 2,040
  tokens: ternary 15.29%, pentary 30.74%, INT4 47.84%, original
  50%. All improved versus own calibrated baseline; INT4 ahead.
- Mixed precision: 30 single-block sensitivity scores on distinct
  WikiText train windows, freeze ranking before LAMBADA evaluation.
  Nine arms, 64 narratives/5,173 target tokens. Ranked 15 pentary
  blocks PPL 47.239 vs uniform 54.815 (-13.82%) and worst-ranked
  62.038 (-23.86%) at equal projected 114.754 MB. Closest 3
  blocks saves 1.35% with 6.94% higher PPL; no mixed arm passes
  preregistered near-INT4 screen. Bounded allocation result, not SOTA.

Do not combine absolute PPL or accuracy across different corpora
as one improvement trajectory. Our quality comparisons are
within the same held-out examples. Teacher-forced next-token
accuracy is not answer quality. All quality screens use dense
FP32 dequantized execution. No native whole-model throughput,
runtime memory, energy or TCO gain measured.

## Critical accounting for publication

Three and five symbols have maximum information capacities
log2(3) and log2(5), not physical bit widths. Our group64 codes:
13-byte ternary payload = 1.625 bits/weight; 22-byte pentary
payload = 2.75 bits/weight (3 per byte, group padding); INT4
nibble payload 32 bytes = 4 bits/weight. One FP64 scale per 64
adds 1 bit/weight: 2.625, 3.75, 5.0 respectively before unchanged
embedding/norm tensors. Projected model storage 91.53/106.46/123.05 MB.

Not a fair comparison to best practical INT4 with FP16 scale
metadata and optimized packing. Merely moving FP64 scales to FP16
would save ~9.95 MB for 1,658,880 groups in each arm, provided
scale rounding is qualified. Pentary also could use denser packing
as MAE demonstrates. Do not equate entropy, serialized bytes
and runtime residency.

## Article plan and release bar

Working title: "Five-Level Scalar Quantization Under a Tight CPU
Adaptation Budget: Matched Comparisons, Negative Results and Mixed
Precision Allocation in a Small Language Model."

Technical report now: hypothesis, frozen protocols, exact
commits, all positive/negative observations, resource failures
and recovery, per-corpus tables and intervals, limitations,
reproducibility. Credit pretrained models, dependencies and
literature. Disclose AI-assisted development; human author
verifies all claims, code and citations and follows venue
authorship/disclosure policy. No public submission yet.

Before a stronger academic or commercial claim:

1. Strong matched baseline: optimized GPTQ/AWQ or equivalent,
   compact group scales, credible 2-bit/ternary comparison
   (ParetoQ/BitDistiller or equivalent), PentaNet/MAE when
   technically comparable. No different-model raw PPL comparisons.
2. Learning curve: preregister equal token/compute budgets,
   multiple independent seeds, disjoint tuning/final evaluation,
   record wall/energy/quality trajectory. At least 135M plus
   another family/larger scale when host available.
3. Finer allocation if it answers a measurable question:
   matrix/group sensitivity, cross-layer interactions, compact
   scale precision, fixed total-byte budgets, same best INT4
   control. Compare algorithms not only alphabets.
4. Native inference: verified exact outputs before optimized
   packed kernel timing on identical real model/hardware,
   actual prefill/decode, RSS/VRAM, context setup, tokens/s,
   joules/token, quality. Integrate only if justified.
5. Independent reproducibility and IP review: seeds/hosts or
   external review, licenses, public-safe reproducer. Scholarly
   prior art is not patent freedom-to-operate. Owner approves
   public release. No patent or absence-of-prior-art claim.

A technical preprint/reproducibility or ML systems workshop
report is more realistic now than a main-track claim of novel
algorithm. If strong baselines dominate, a careful negative-
results report is still worthwhile; stop product investment.
If an equivalent-quality storage, compute or energy advantage
survives, it becomes the main contribution.

## Preservation and custody

Every experiment's signed commit and hash-only receipt is linked
in the evidence index. Raw weights, captures, teacher outputs
and checkpoint tensors remain local. A separate Gold archive of
238 selected artifacts (2,200,356,981 bytes) was copied and
byte-hash verified; manifest digest in index. Upstream licensed
inputs separately pinned. Same-disk archive, NOT off-host backup.
Protected E28/E29 logs remain in original custody; committed
audit evidence preserved. No raw transcript, credentials or
tensor values publicly uploaded. Private chat archive retains
671 available visible messages, dates and IDs; pagination flagged
partial, not complete tool trace or scientific primary source.

Keep this index append-only by experiment: hypothesis, prereg
SHA, executed SHA, environment/pins, artifact digest, result/
negative result, stop condition, review and decision. Revisit
literature before new experiment or publication. Preserve
private chat snapshots and share-safe research log, and prefer
an owner-approved independent backup of licensed/derived
artifacts when second storage host is available.
