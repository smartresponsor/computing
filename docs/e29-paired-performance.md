# E29 paired CPU/GPU projection and weight reuse screen

Status: CPU baseline measured; GPU timing contract proposed, not implemented or authorized.
Baseline: E28 final supervisor 28553ac1dac9b0e366fe6e4b503326a86c41b688;
oracle/loader 3086137c232594fdd7e164d9f9d15441d38cfa78.
No production configuration changes.

## CPU reference measurement

Exact 16 E28 Stage 3 cases, both alphabets, B=1/4 for four shapes.
The E28 independent generator and manifest bind logical weights, canonical packed weights,
activation bytes and every expected signed i64 output. The script verifies all hashes
before invoking the release-mode existing packed CPU oracle, checks every output byte
through exact i64 comparison, and refuses fallback. Gold Intel i7-9750H, all 12 logical
CPUs available, single-thread oracle, no pinning, three paired repetitions per case
(96 exact calls). This is a preliminary latency screen, not a stable tail-latency claim.
Cold here means rebuilding host prepared packed representation (includes decode validation,
copy and hash) then executing; warm means retaining that exact host representation.
The implementation decodes packed weights on every execution; do not confuse warm
packed host reuse with optimized retained CPU weight reuse. File I/O and validation
against the expected vector are excluded from the timed API; process wall time is separate.
No GPU was opened or queried for this CPU baseline.

| Shape | Ternary B1 cold/warm | Ternary B4 cold/warm | Pentary B1 cold/warm | Pentary B4 cold/warm |
|---|---:|---:|---:|---:|
| 1024×1024 | 27.698/11.937 | 28.147/16.066 | 32.837/13.716 | 37.160/19.052 |
| 2560×2560 | 94.741/25.121 | 68.524/47.992 | 86.490/37.881 | 103.671/55.351 |
| 6912×2560 | 190.916/83.474 | 227.097/132.670 | 250.375/104.113 | 439.650/147.933 |
| 2560×6912 | 182.795/83.505 | 239.082/134.078 | 251.465/107.779 | 299.819/159.130 |

Values are median milliseconds, n=3 per cell. Do not report p95 from n=3 as a robust
tail estimate. Raw data: [CPU receipt](../qualification/e28-external-supervisor/fixtures/e29-cpu-packed-oracle-receipt.json).
Receipt SHA256 627dd78fc005e5b5fbba2e6b9311623f7475388ff943bcb28d3ea477f56990ba;
Rust source SHA256 20599ba25a37df4ff071f5ae30c4e96e72277e327617f95b04b2e8516dca6b2a.
Release binary 89596f81bf0ea746a5569714a3ece362e33e8baedde814711eb1672b38b1966b.
Build and Clippy -D warnings pass on pinned Rust 1.101.0.

## Proposed paired device contract

1. Use the identical E28 Stage 3 manifest and independent exact oracle, with separate
   fresh-process cold and same-context warm executions. A pair is not an unbounded loop.
   Pilot a single small shape first; future warm pair must account for exactly two
   launches, two outputs and two guard checks on a single pinned immutable weight object.
   Weight upload count must be one; every cold fresh process must upload once.
2. Use monotonic host durations for initialization/context/module, packed host
   preparation, weight allocation/upload, activation allocation/upload, output guard
   initialization, launch plus synchronization, output readback/guards, release and
   close; include API wall and externally observed end-to-end wall separately.
   Host driver-call latency is not device-event kernel timing. Include transferred
   bytes (weights, activation, output and guards) and cached bytes; report absent
   phase timings as unavailable, not zero. Retain raw duration samples, no double
   count nested phases. Compare cold and reuse separately; all results must match.
3. Native protected supervisor remains authoritative: exact sealed worker and
   manifest, explicit owner grant with bounded scope and time, no fallback or
   automatic retries, raw telemetry, full output custody, independent oracle, guard
   checks, zero leftover allocations, role cleanup and stable idle return. Preserve
   all E28 thermal, power, resource, sensor gap and kernel-journal gates. No longer
   or larger run merely to improve benchmark numbers. Current E28 grant is consumed.
4. CPU comparator must include fresh equivalent-quality Quintrit wide AVX2 and
   retained-weight paths where supported, using the same ternary inputs; explicitly
   record unsupported pentary rather than compare unmatched semantics. Reproduce
   the earlier E04 optimized baseline on Gold, keeping CPU packed-oracle timing
   labeled as reference only. For robust tail claims use sufficient preregistered
   independent repeats, report environment/affinity and thermal constraints.
5. The distinct timed worker/result contract must bind case, iteration, artifact
   hashes, device PCI identity and nonce; reject duplicate, missing, malformed,
   inconsistent or unbounded phase evidence; preserve all actual numerical bytes.
   Test no-GO, invalid phase, duplicate/reordered iteration, wrong hash, output mismatch,
   allocation/reuse count mismatch, resource fault and cleanup. No activation until
   offline qualification and new bounded owner authorization.

No crossover or GPU performance result is claimed. E30 remains held until a comparable
CPU/GPU receipt supports a device-selection decision.
