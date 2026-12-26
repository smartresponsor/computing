# P18 Real-model validation design

Status: planning only, drafted 2026-12-21 (America/Chicago) under owner
GO for this package. This document pre-registers how a real model
would be accepted or rejected before any experiment runs. It admits
no model, downloads no weights, runs no evaluation, and claims no
quality result. The P07 recommendation remains preliminary and
unconfirmed, and every E-package beyond the narrow authorizations
already recorded remains `HOLD_OWNER_GO`. Depends on P09 (benchmark
protocol) and P17 (integration boundary); reads with P01 (claim
register C10/C11), P03 (IP and supply chain), P10 (oracle
verification), P11 (lab hosts), and P12 (quantization).

Today the position is simple and must stay visible in every later
receipt: no model weights are admitted (P03), every checkpoint is
`unverified-excluded`, the quality metric behind the owner's ≤1%
bar is not yet preregistered (P01 C11), and pentary is an untested
hypothesis with no model and no quality data (P01 C10, P12). This
protocol exists so that none of those gaps can be papered over by a
good-looking number produced first and justified afterwards.

## Two different comparisons, never merged

Real-model work contains two comparisons that answer different
questions. Mixing them is the main failure mode this design forbids.

1. **Same-model parity.** The same admitted checkpoint, the same
   discrete weights and scales, the same inputs, executed through
   Computing and through a reference path. Where the discrete
   representation is identical, the integer result must match the
   E01 oracle exactly (P08/P10); any difference is a correctness
   failure, not a quality trade-off. Parity says the machinery is
   faithful. It says nothing about whether the quantized model is
   any good.
2. **Alternate-model quality.** A differently quantized or
   differently trained model — ternary against a higher-precision
   reference, pentary against ternary, one scale scheme against
   another — compared on a quality metric. These are different
   models. Their outputs are expected to differ, and presenting
   their agreement or disagreement as "exact parity" is prohibited.
   Quality says whether the lossy choice (P12) costs more than the
   owner agreed to pay. It says nothing about kernel correctness,
   which parity already settled.

A receipt must state which comparison it reports, in its first
paragraph. A number without that label is not evidence.

## Admission before experiment

No checkpoint, dataset, or tokenizer enters an experiment until it
is admitted in writing, in the same change that first uses it,
following P03. Admission records, per artifact:

- identity: publisher, model or dataset id, revision or content
  hash, file list with hashes, and where it was obtained;
- license: the exact terms for the weights or data themselves, not
  the source repository's license (P01 C16: model terms do not
  follow source licenses), covering research use, redistribution of
  derived measurements, and — separately — commercial use and
  redistribution of derived weights, which stay unanswered legal
  questions until the owner rules (P03);
- provenance: training or derivation lineage as far as the
  publisher states it, including whether the checkpoint is natively
  low-bit trained or post-training quantized from a named parent,
  because that decides which comparison above is even meaningful;
- tokenizer and configuration as separate artifacts with their own
  identity and license, since changing either changes the model
  being measured.

Unverified material stays excluded regardless of technical merit.
A model card that cannot be read, a license field that cannot be
checked, or a revision that cannot be pinned means the artifact is
not admitted; the experiment does not start and the blocker is
reported as `BLOCKED`, never rounded into a pass (P10 vocabulary).
Formats are not weights: admitting a GGUF or I2_S layout (P03)
admits no checkpoint stored in it.

Datasets follow the same rule. Calibration data, evaluation data,
and any prompt set are admitted artifacts with license and hash.
Unlicensed or unidentified data invalidates any quality claim built
on it (P12).

## The ≤1% bar must be made measurable first

The owner's value bar (P01 C11) is at most 1% quality degradation
alongside a speed, memory, or energy advantage. As recorded, "1%"
does not yet name a quantity, and this design does not invent one.
Before the first quality experiment, the owner must preregister, in
the repository:

- the metric: for example perplexity on a named held-out corpus, or
  accuracy on a named task suite, or both with a stated primary;
- the reference: exactly which admitted model and representation
  the candidate is compared against;
- the direction and arithmetic of the percentage: relative change
  of the metric, absolute percentage points, or a ratio, with the
  formula written down — 1% relative perplexity and 1 percentage
  point of accuracy are different bars and must not be swapped
  after seeing results;
- the evaluation set identity and size, disjoint from calibration
  (below), large enough that the bar is distinguishable from
  sampling noise, with the uncertainty method named (for example a
  paired bootstrap over evaluation items) and the decision rule for
  intervals that straddle the bar — the default is that a result
  whose interval crosses the threshold has not passed;
- what happens on failure: the lane stops or returns for an owner
  decision; the threshold is not renegotiated inside the receipt.

Until that preregistration exists, the only honest quality
statement is "not yet measurable", and no experiment may be
described as within or outside 1%. Speed and memory numbers from
synthetic workloads (P09) license no quality claim in the meantime.

## Calibration and evaluation stay separated

Quantization calibration (P12) and quality evaluation use disjoint
data, enforced by identity, not by intention:

- calibration, tuning, and evaluation sets are three named,
  hashed, admitted artifacts; overlap between calibration and
  evaluation invalidates the quality claim outright, and overlap
  between tuning and the final evaluation set demotes the result to
  exploratory;
- scales, group sizes, clipping choices, and any learned parameters
  are frozen and versioned with the tensor (P12) before evaluation
  begins; recalibrating after seeing evaluation results starts a
  new experiment with a new receipt, it does not amend the old one;
- prompts, context length, decoding settings, and retrieval
  configuration, where used, are part of the preregistration:
  fixed, recorded, and identical for candidate and reference.
  Retrieval, if ever in scope, is measured as a system change, not
  credited to the kernel; a candidate with retrieval against a
  reference without it is not a quality comparison;
- seeds and sampling parameters are recorded; greedy or otherwise
  deterministic decoding is preferred for acceptance, and any
  sampled evaluation reports its seed set and spread.

## Baseline comparison

The reference side of every comparison is the best admitted
alternative, not a strawman:

- for parity, the reference is the E01 oracle on identical discrete
  inputs (P10), plus the admitted upstream path (Quintrit or
  BitNet at its P03 pin) where it executes the same representation;
- for quality, the reference is the same parent model in its
  admitted reference representation, evaluated with the same
  tokenizer, prompts, context, and decoding; where the candidate
  is a natively low-bit model with no higher-precision parent, the
  reference is the owner-named comparable admitted model, and the
  receipt says plainly that the comparison crosses models;
- for speed, memory, and energy alongside quality, P09 governs:
  same host under P11 verification, packing and preparation priced
  separately, energy only from a real counter or recorded as
  unavailable, token throughput reported with batch, context, and
  phase (prefill versus decode) separated, never as one blended
  tokens-per-second figure;
- quality and cost are reported together or not at all: a quality
  pass without its measured cost, or a speed claim without its
  quality receipt, does not satisfy the C11 bar, which is a joint
  condition.

## Pentary stays a hypothesis until a model exists

Pentary weights are defined mathematically (P08/P12/P13) and
nothing more. There is no pentary model, no pentary kernel, and no
quality data, and none of the nine P02 candidates documents
pentary. Therefore:

- no pentary quality, speed, or memory advantage is claimed,
  implied, or used to justify kernel work;
- the first pentary quality evidence requires an admitted pentary
  checkpoint or an admitted parent quantized to pentary under P12
  with calibration, compared against ternary from the same parent
  under this protocol — same data, same metric, same bar;
- until that evidence exists, pentary remains behind its P14 gate:
  model and metric first, kernel afterwards.

The same discipline applies to adaptive sparsity: a density
distribution from an admitted model first, claims afterwards.

## Reporting, including failures

Every real-model experiment produces a receipt in the repository,
whether it passes, fails, or is blocked. The receipt records:

- the comparison kind (parity or quality), the preregistration it
  executed, and any deviation from it, named as a deviation;
- admitted artifact identities and hashes for model, tokenizer,
  datasets, and code pins on both sides;
- the metric values for candidate and reference, the computed
  degradation by the preregistered formula, the uncertainty
  interval, and the verdict against the bar: `PASS`, `FAIL`,
  `BLOCKED`, or `UNKNOWN` in P10 vocabulary, with unknown never
  reported as pass;
- cost measured under P09 on a P11-verified host, or explicitly
  recorded as not measured;
- failures in full: quality misses, parity mismatches with the
  smallest reproducing case, admission blockers, and invalidated
  runs with the reason. A failed or invalidated run is retained,
  not deleted, and a rerun is a new receipt that references it;
- what the result does not show: other models, other datasets,
  other hosts, and production readiness are out of scope unless
  measured.

Selective reporting — publishing the passing seed, dataset, or
checkpoint and omitting the rest — invalidates the acceptance.
The set of experiments run under a preregistration is itself part
of the receipt.

## Acceptance sequence

In order, each step gating the next:

1. Owner preregisters the metric, reference, formula, evaluation
   set, and failure rule for the ≤1% bar.
2. Model, tokenizer, and datasets are admitted under P03 with
   identity, hash, and license recorded; anything unverified stops
   the sequence as `BLOCKED`.
3. Same-model parity against the oracle passes exactly; a parity
   failure stops the sequence as a correctness defect, not a
   quality result.
4. Calibration is performed on calibration data only, frozen, and
   versioned; evaluation data remains untouched until evaluation.
5. Quality is evaluated once under the preregistration, with
   uncertainty, and judged against the bar by the preregistered
   decision rule.
6. Cost is measured under P09 on a verified host and reported
   jointly with quality against the C11 condition.
7. The receipt is published with failures included; the owner
   decides what the result authorizes next. A pass authorizes
   nothing by itself beyond the next named step.

## Open owner questions

- Q1: Which metric and dataset define the ≤1% bar, and is the
  percentage relative or in percentage points?
- Q2: Which model is the first candidate for admission, and may
  its weights be verified now or does admission stay deferred?
- Q3: Is the first quality comparison ternary against a
  higher-precision parent, or a natively low-bit model against a
  named comparable model?
- Q4: Does retrieval belong in any acceptance scenario, or is it
  permanently a consumer-side system concern (P04/P17)?
- Q5: What energy measurement, if any, is available on the lab
  hosts, given P09 records unavailable energy as unavailable?

This package authorizes no download, no calibration, no
evaluation, and no kernel or backend change. It is the acceptance
protocol those steps would have to satisfy, written before any of
them run.
