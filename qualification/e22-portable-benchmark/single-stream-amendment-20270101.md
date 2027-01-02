# R730 F5/E22: continuation of consumer CPU-first inference research

**Owner scope clarification, 2027-01-01 (America/Chicago).
Documentation only; DRAFT / HOLD_OWNER_GO for live work.**

## Consumer hypothesis and continuity

Determine how much useful inference for one agent can be obtained from
inexpensive, readily available CPU hardware before dedicated GPU investment
is justified. Begin with one agent on one physical processor in commodity
equipment (laptops, mini PCs, thin clients: intended consumer use cases,
not all measured platforms). One processor may have several physical cores;
one agent does not imply one core or software thread.

Continue the same research on affordable older server CPUs. Increase
physical core allocation for the same inference sequence and determine
attainable throughput, latency, saturation and resource/cost tradeoffs.
Ask when adding CPU cores or CPU hardware ceases to be practical compared
with a GPU at equivalent workload and quality. A CPU plateau alone does
not prove a GPU advantage.

This is the planned continuation of P09, M5, F1-F4 and E22, not a new
research track. Carry forward measured Gold CPU and laptop GPU results
at their original evidence level. Do not restart finished Gold research
or change its conclusions. Native versus KVM is only an optional
measurement control, not a new consumer hypothesis or required campaign.

## Carry-forward evidence and comparison contract

- [P09](../../docs/p09-benchmark-protocol.md) separates single-thread
  operator results from physical-core scaling (2/4/8/16, full socket,
  dual socket). Operator batch sizes are not independent agent counts.
- [M5 decision plan](../../docs/m5-campaign-closeout-r730-decision-plan.md)
  preserves CPU-first design, real-model baseline, R730 transition,
  economics and adoption/product gates. Positive and negative results stand.
- [F4 protocol](../fused-low-bit/f4/PROTOCOL.md) and [F4 result](../fused-low-bit/f4/RESULT.md)
  connect one pinned logical CPU on Gold to audited F3 laptop GPU
  measurements for the same two shapes and B1/B4 fixtures. F3's positive
  kernel-only signal and F4's negative warm host-returned GPU practical
  gate both remain valid.
- [Gold BitNet smoke](../m5-bitnet-smoke/) is actual single-sequence CPU
  inference with two software threads, not a physical-core scaling curve
  or strictly matched 32-token E22 measurement.
- [P11](../../docs/p11-lab-hardware-plan.md) requires physical host evidence;
  VMs were originally excluded. [E22](README.md) supplies the existing
  pinned real-model single-sequence baseline. Unsupported B=4 independent
  sequences and [capacity alternative](cpu-agent-capacity-plan.md) remain
  historical proposals excluded from current scope.

| Lane | Existing anchor | R730 continuation |
|---|---|---|
| F5 matched operators | Frozen F3 GPU / F4 CPU fixtures, raw results and hashes | Where admitted, use existing operator workloads, exact-output oracle and matched full host-output timing on server CPU. Start with matching one-thread baseline; separate implementation changes from core count. Reuse historical operator figures for matched cells; distinguish kernel-only and transfer-inclusive timing. |
| E22 actual inference | Pinned model/engine and Gold BitNet smoke | Same model, tokenizer, input IDs, output IDs/count, settings and timing boundaries for matched comparisons. Vary physical cores and worker threads for one sequence. Earlier smoke remains feasibility evidence; mismatched settings are labelled, not converted into a strict speed ratio. |
| F7/E24/P19 consumer decision | Existing operator and model evidence at their respective levels | Compare useful throughput, TTFT, latency, memory and measured energy/cost when available. A numerical end-to-end GPU crossover needs matched model-level GPU evidence, not operator timings. |

Each new result must reference its historical workload/fixture, relevant
commit, receipt/hash and timing boundary, or disclose why unmatched.
No new synthetic sweep, GPU run or model change merely because hardware
changed. A strictly necessary missing matched comparison is a bounded,
separately approved continuation, not grounds to discard prior results.

## Unit of work and independent variable

Exactly one application agent, one active independent inference sequence,
one inference workload per timed observation. Hold agent/session count at
one; do not parallelize observations. Software worker threads within a
single inference are not agents. Token batching or microbatching within the
sequence is not concurrent requests. Do not reinterpret original B=4.

Vary allocated physical cores: start at one core/one execution thread,
then 2, 4, 8, 16 where feasible, a complete socket and both sockets when
feasible. Deduplicate equivalent configurations; reserve system resources.
Freeze actual CPU sets after P11. Record execution-thread count, affinity,
socket, SMT sibling placement, memory policy and NUMA locality. Initially
use one logical CPU per physical core. SMT and cross-socket/NUMA effects
are separate labelled controls, not extra physical cores. Guest vCPU count
or virtual topology alone is not physical-core evidence.

## Optional methodological control: physical host versus compute VM

Compare native nonprivileged execution on the host OS with a matched KVM
guest on the same R730xd only if needed to interpret CPU results and after
separate authorization. This control must not delay the original research. Protect
Proxmox and other workloads; no global host installs, VM placement changes
or service stops without a separate grant.

For each pair, document actual host CPU set, vCPU-to-host thread mapping,
SMT/NUMA and memory placement, CPU model/ISA exposure, reservations and
background load. Match physical resources, model bytes, tokenizer,
input IDs, deterministic generation and output token gate. Match source,
compiler/options, binaries and libraries where feasible; document unavoidable
differences. Match warmup, time boundaries, temperatures and repeat counts.
Record guest steal/scheduling and host contention where available.
Uncontrolled differences prevent a pure virtualization-overhead claim;
label unmatched pairs or BLOCKED. Do not infer pinning from guest topology.
This extends the original P11 boundary prospectively, not retroactively.
Keep physical and virtual receipts separate.

## Measurement and saturation

For E22, preserve model/source pins and quality requirements until explicit
admission changes them. Retain fixed prompts, context capacities 128/512,
32 useful generated tokens, deterministic greedy settings, one untimed
warmup and three timed observations per supported configuration. Freeze
input and output token IDs and stopping semantics. Measure prompt-eval
and decode time, useful decode tokens/s, instrumented TTFT, end-to-end
latency, process memory, CPU clock/thermal/throttle and energy only where
measured. Missing energy or TTFT is unavailable, not zero. Compare
operator results only to operator results; compare full-model results
only to matched full-model evidence. For F5, preserve F4 fixture hashes,
exact-output oracle and matched full host-output timing; report changes in
implementation separately from core count. A matching one-thread R730
reference links to earlier Gold results. Cross-hardware comparisons are
not isolated backend speedups.

Report S(n) = T(n)/T(1), E(n) = S(n)/n, marginal throughput gain per
additional core, repeat variability and latency/resource tradeoffs.
Preregister a practical marginal-gain threshold and repeatability rule
before timing. Identify saturation only over observed feasible core counts;
no assumed plateau or unmeasured extrapolation. Separately assess the
minimum CPU cores for an agreed latency/throughput target, marginal cost
of more cores, and whether a matched GPU alternative meets the same target
at lower resource/cost burden or materially better performance. Use actual
price provenance and measured energy, with meter/domain/interval when
available. If matched full-model GPU evidence is unavailable, report that
crossover as unresolved while preserving previous operator comparisons.

## Gates and budgets

1. Obtain separate owner GO for bounded P11 read-only physical inventory,
   topology, memory and health. Guest inventory is insufficient.
2. Verify pinned model availability/hash and license, compatible engine,
   build provenance. Freeze actual supported one-sequence rows, placement,
   saturation rule, comparison arms and stop condition.
3. Submit concrete finite rows for a new owner GO before execution.
   Retain E22's 30-minute readiness bound, 2-hour campaign cap including
   warmup/setup, maximum 48 timed observations and 30-minute review bound.
   Do not promise the full Cartesian product: select a bounded subset or
   separately preregister a future campaign; no post-hoc extensions.
   E22 is CPU only; a new GPU run requires its own authorization.
4. F5 remains pending; historical F6 (independent concurrent sessions)
   is deferred/out of scope, not completed. F7 may examine resources for
   the same single stream and consumer CPU/GPU decision if separately admitted.
   Preserve E24/P19/E04 product gates independently of consumer conclusions.
   Any F5 operator execution requires bounded admission. No independent agent
   concurrency, cluster scaling, production activation or new synthetic
   campaign.

The hashed E22 protocol, matrix examples, historical F1-F4 evidence and
checksums are unchanged. A new runnable/versioned protocol and matrix must
be approved before timing; this amendment does not make the old HOLD
matrix executable. No new measurement is asserted.
