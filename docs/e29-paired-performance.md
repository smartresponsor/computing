# E29 paired CPU/GPU projection and weight reuse screen

Status: CPU reference and Quintrit AVX2 comparator measured; pure GPU timing receipt contract validated offline. Opt-in driver phase instrumentation, paired execution core and cross-language wire codec pass offline. Distinct worker entry, Rust paired supervisor and held native coordinator/relay draft now pass offline. E29 registered timing matrix PASS: 16/16 distinct GPU timing fixtures, 48/48 cold/warm pairs, 96 actual GPU launches. Protected bulk raw audit PASS; E30 design proposal recorded.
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

## Optimized ternary CPU comparator (Gold)

Existing Quintrit wide AVX2, exact upstream revision 7069d80c91de34178204a7baf1ee915bff62ef1c,
locked Cargo dependency fetch followed by offline release build and Clippy -D warnings.
Five paired repetitions per ternary shape (8/8 cases, 80/80 exact calls), Rayon threads=1,
same Gold CPU and fixture hashes. Explicit Quintrit backend only, no fallback. Cold includes
logical-weight validation and tiling/packing (not the same packed-import scope as the CPU
reference); warm retains transformed weights without re-decoding or re-packing. The
eight pentary fixtures are unsupported by this backend, not credited as comparator passes.

| Shape | B1 cold/warm ms | B4 cold/warm ms |
|---|---:|---:|
| 1024×1024 | 11.603/0.122 | 10.934/0.468 |
| 2560×2560 | 62.312/0.604 | 66.175/2.551 |
| 6912×2560 | 168.444/1.510 | 167.200/6.652 |
| 2560×6912 | 176.456/1.717 | 179.234/6.254 |

The optimized CPU warm path is already much faster than the packed reference;
using the reference alone to claim GPU speedup would be misleading. Five samples
are descriptive medians, not reliable p95. Further BitNet comparison remains open.
[Raw comparator receipt](../qualification/e28-external-supervisor/fixtures/e29-cpu-quintrit-receipt.json)
SHA256 9c7b8a991faf66038a97c96ebb72a6f708f0a462a65ed6aac4adb57ce82a0d4f.

## Offline receipt validator

The pure [contract](../qualification/e28-external-supervisor/tools/e29-timing-contract.py)
validates one bounded cold/warm pair against independently supplied exact identity and
two complete output byte buffers. The 5-second cap is shared across both launches,
not increased. The cold execution allocates three device buffers and uploads packed
weights, activations and initialized guarded output; the warm execution allocates two,
reuses the exact device weight copy and transfers only activations and initialized
guarded output. Both download the full guarded result. Two guards, two synchronized
launches, one weight upload, zero final live bytes. Timing phases are nonoverlapping host
API intervals; unspecified overhead remains separately attributable. This validator
cannot authenticate native custody or authorize a launch by itself.

Offline tests pass for all 16 registered fixture shapes and 32 negative mutations
(25 schema/identity/count/time/transfer failures and seven framing/order/output failures).
Driver phase instrumentation is now available as an offline-qualified patch. Paired execution core, wire codec, distinct worker entry and held native data-plane draft pass offline. At this offline checkpoint, sealed native live audit was pending; now see final audit below.
No live flag, device access or active profile changed.

## CUDA driver instrumentation (offline only)

[Exact patch](../qualification/e28-external-supervisor/fixtures/e29-driver-timing.patch)
against loader 3086137c232594fdd7e164d9f9d15441d38cfa78, SHA256
7fcdfb814804f2631e4f52e98b9f623c23a1dbb751627ea0e2e4a5f724318bde.
Opt-in `e29-timing` measures success-only allocation, H2D, launch+sync, D2H and free
host wall intervals with cumulative checked call/byte counts. Fault or arithmetic
overflow invalidates timing evidence; no timing error interrupts existing cleanup.
Ordered snapshots give checked per-execution deltas. No new CUDA FFI or context
ownership policy, kernel, live gate, native role or active runtime change.

[Replay qualifier](../qualification/e28-external-supervisor/tools/qualify-e29-driver-timing.sh)
uses a fresh exact archive with the pinned patch and Rust 1.101.0. Default tests
20 PASS, optional timing+native-role tests 22 PASS (real GPU test ignored in each),
both Clippy -D warnings, fmt and release build PASS. Mock verifies exact four-byte
upload/download, alloc/free and two launch+sync observations, checked delta and
fault invalidation. [Receipt and hashes](../qualification/e28-external-supervisor/fixtures/e29-driver-timing-receipt.json).
The built worker is **not** an E29 live worker: no cold/warm pair wire path or grant yet.

## Paired execution and exact five-frame transport (offline)

[Producer patch](../qualification/e28-external-supervisor/fixtures/e29-paired-producer.patch)
SHA256 7fba6de6601fafcb53b4b044cd80b3bef7f828916822d1fe8d26d4d6e9d5d29c, applied
after the pinned driver-timing patch. The opt-in Rust core accepts an existing fresh
loader, not an authorization or a driver-open operation. It runs one cold and one warm
exact computation on the same context, with a single device weight upload; checks
allocation/free/transfer/launch/guard counts and every i64 result; on every error
attempts weight release and context close, never emits partial results. Bounds
execution pair to 5 seconds in-process; the external supervisor remains mandatory
for a hard deadline including host preparation and context open.

Rust wire encoder emits bounded PAIR1, STEP1 cold, DATA1 cold, STEP1 warm, DATA1 warm
frames. Strict Python decoder binds case, nonce, hashes, exact device, all phases and
counts; verifies both complete outputs independently. No transport provider,
grant path or GPU-launch CLI added. The raw bytes remain separate through decoder.

Fresh archive [replay](../qualification/e28-external-supervisor/tools/qualify-e29-paired-producer.sh):
20 default/24 feature Rust tests passed, one real GPU test ignored per configuration,
both Clippy -D warnings, fmt, release build and example build passed. A mock pair
tests seven failures including wrong result, unexpected reupload, wrong length,
nonfresh context, missing guard and release/close failures. Wire tests reject
14 malformed/duplicated/corrupt/reordered frame variants. Actual Rust encoder
to Python decoder passed all 16 registered fixture shapes and 2,088,960 actual
independent reference bytes over 32 synthetic output frames. **Times in these
wire-only fixtures are synthetic, not device measurements.**

[Evidence receipt](../qualification/e28-external-supervisor/fixtures/e29-paired-producer-receipt.json).
The separately held native data-plane draft is now implemented below. Existing E28
native one-launch path and consumed grant remain unchanged.

## Held native E29 draft (offline)

Separate `e29-worker` executable accepts only native worker identity and exact
`JOB29` case/nonce/artifact/manifest/input hashes/PCI/two-launch binding, then
READY and exact GO. All 16 regenerated fixture inputs and outputs match original
pins; denied GO and five wrong bindings invoke no backend. Release build with
native role feature refuses UID 1000 before input. Original tested binary
9f6b3a856815a5ae3f1b4230cdbd3112831ac32e9c58c9f6e0d038e7e7974b1d;
fresh replay passes but binary hash differs due build context. No new entry in
existing E28 worker. [Rebuild](../qualification/e28-external-supervisor/tools/qualify-e29-held-entry.sh).

[Supervisor adapter patch](../qualification/e28-external-supervisor/fixtures/e29-supervisor-adapter.patch)
adds distinct two-output mode and held native coordinator entry with two launch
binding, two guard checks, both exact output vectors, trusted containment and
actual zero exit. Existing E28 behavior unchanged; 60 tests in each default
and E29-feature configurations pass, both Clippy and fmt pass. Maximum
pair relay actual subprocess test accepts both 27,648-value outputs, rejects
seven malformed/incorrect/oversized/unclean variants. Unprivileged release test
refuses coordinator role before host/GPU access. Original exact supervisor binary
03720353f865586474788f2fb65470db44b9221212e929bf8be3a779773b77d3.

[Native draft generator](../qualification/e28-external-supervisor/tools/e29-generate-native-draft.py)
derives pinned Stage3 source into a distinct held profile with version 2 E29-only
pilot/batch scope, same protected ordered single-use ledger, same native role
and sensor/journal/idle gates, separate raw cold/warm output files, exact raw
pair wire and canonical timing receipt. The existing installed profile and grant
are untouched. 16/16 fixture admission and exact paired wire checks, negative
old scope/artifact/window/replay/custody checks, and four actual held entry
refusals pass. Full synthetic coordinator data-plane rehearsal passes one good
case; sensor thermal fault, wrong warm output and timing mutation fail without
a final receipt. All data-plane timing/telemetry in this rehearsal are synthetic.

[Draft evidence](../qualification/e28-external-supervisor/fixtures/e29-native-draft-receipt.json).
## Two-pair pilot prepared (not activated)

[Prepared receipt](../qualification/e28-external-supervisor/fixtures/e29-pilot-prepared.json).
Owner switch verifies all 48 prior model-shaped results and current consumed
42-case grant, exact root artifacts, zero socket connections, no active roles,
and unchanged MCP service PIDs. A single root-only transaction backs up the old
profile, replaces only the sealed E29 artifacts (with the unchanged sensor
contract), verifies all bytes and restarts only the three existing sockets;
rollback restores old files and removes new files. The E29 version 2 pilot grant
admits exactly one ternary and one pentary 1024×1024 B1 pair within 30 minutes.
No compute at installation.

Client uses the existing Bootstrap execution identity, stable external idle
(two consecutive samples at or below 67 C), exact grant and profile hashes,
separate single-use attempt records and no retry. Both actual numerical vectors
are also exported by the protected coordinator: client verifies each exact
digest and extent, complete phase contract and reconstructed wire/timing
hash. Updated synthetic native rehearsal and two pilot client fixtures plus
eight client negative cases pass. No live GPU timing or production readiness
is claimed from preparation.

## First two real GPU pairs — PASS (one sample per configuration)

The owner activated the exact version-2 pilot grant, following a pre-mutation
group-write custody refusal corrected by sealing staging files. The original
E28 scope remained unchanged until the owner switch. Bootstrap ran both
authorized pairs independently; the grant is consumed and all three sockets
show 2 accepted and zero connections. No automatic retries or further launches.

| 1024×1024, B1 | Ternary (ms) | Pentary (ms) |
|---|---:|---:|
| Host preparation (logical packing and validation) | 62.814 | 77.031 |
| Context/module initialization | 588.240 | 479.397 |
| Cold GPU API (includes allocation, upload and synchronized compute) | 2.407 | 1.097 |
| Warm GPU API (same context and retained weights) | 0.289 | 0.302 |
| Context close | 152.759 | 154.145 |
| Entire measured pair | 806.752 | 712.197 |

Warm execution transferred 9,280 bytes H2D versus cold 219,200 (ternary)
and 359,488 (pentary). Both D2H copies include all 8,256 guarded bytes.
One device weight upload per pair, two synchronized launches/two output
guard checks; zero final live allocation. 32,768 exact numerical bytes,
102 sensor samples and six role cleanup observations. Both outputs from
each pair were independently verified by the client with input, wire,
timing and artifact identities. The protected bulk raw audit was pending at this pilot checkpoint; final audit below passed.

The first ternary warm GPU API latency of 0.289 ms is slower than the
existing exact optimized Quintrit AVX2 CPU warm median of 0.122 ms for this
fixture. This is one exploratory GPU sample, not a crossover result; the
pentary comparator is the packed CPU reference, not an equally optimized
CPU pentary implementation. Cold context creation/close dominate the small
fixture pair. Next measure additional registered sizes and repeats, then
compare equivalent end-to-end scopes and amortized preparation. No speedup,
p95 or production dispatch claim.

[Live pilot consolidated receipt](../qualification/e28-external-supervisor/fixtures/e29-pilot-receipt.json)
SHA256 177f8c5443b583753a6c37c66f3b32ae8057a33d2a3ad659822e915f6c89f5ca;
[ternary raw client receipt](../qualification/e28-external-supervisor/fixtures/e29-pilot-case-0.json),
[pentary raw client receipt](../qualification/e28-external-supervisor/fixtures/e29-pilot-case-1.json).
Further GPU work requires a new bounded owner grant.

## Remaining matrix campaign prepared

Registered target: 16 model-shaped fixtures × 3 independent cold/warm pairs = 48 pairs
(96 real GPU launches). The two pilot pairs count once each. The remaining 46 pairs
are preregistered in ascending operation count within repeat rounds; both alphabets
and both batch sizes retained. [Exact case list](../qualification/e28-external-supervisor/fixtures/e29-matrix46-cases.json),
SHA256 6358383c10ffa6495dd7c2d43b754a7706cef907bddd289d6c17fe7b815eb428.
The existing worker, supervisor and all sensor/safety artifacts remain byte-identical.
A single exact owner grant renewal verifies the two prior protected receipts and raw
outputs, requires idle sockets, and changes only the grant to an E29 batch with
the fixed 46-case scope, at most 30 minutes. Client runs cases sequentially with
the same two-sample <=67 C cooldown, independently verifies both actual vectors
and timing/wire receipt, and stops on first fault or expiry; no automatic retry
or grant extension. [Owner renewal](../qualification/e28-external-supervisor/tools/e29-owner-renew-matrix.py);
[client](../qualification/e28-external-supervisor/tools/e29-run-batch-case.py).
Owner activated this exact campaign; all 46 remaining pairs passed with the unchanged pinned profile and consumed grant.

## Full registered timing matrix — 48/48 PASS

All 16 cases have three exact cold/warm pairs. 96 actual GPU launches, 6,266,880
bytes of actual independently verified numerical output, 2,800 raw sensor samples,
144 role cleanup observations; the second grant consumed with 46 accepted and zero
connected sockets for each role. No admitted failed attempts or retries. Stable idle
and existing hard telemetry gates retained; passive cooldown increased as temperature
approached 67 C, without changing the limit. Independent consolidated root raw audit PASS (all native protected receipts and Bootstrap exact output/timing verification passed).

Median ms, three GPU pairs per shape, packed CPU reference and optimized Quintrit
have the prior recorded sample counts. Cold GPU API excludes context and host preparation.
Warm GPU and Quintrit are retained-weight API paths, not equal whole-process costs.

| Shape / alphabet / batch | GPU cold API | GPU warm API | GPU pair total | CPU packed warm | Quintrit AVX2 warm |
|---|---:|---:|---:|---:|---:|
| s3-ternary-1024x1024-b1 | 2.314 | 0.289 | 705.429 | 11.937 | 0.122 |
| s3-ternary-1024x1024-b4 | 0.979 | 0.367 | 711.614 | 16.066 | 0.468 |
| s3-pentary-1024x1024-b1 | 4.490 | 0.302 | 685.413 | 13.716 | unsupported |
| s3-pentary-1024x1024-b4 | 3.968 | 0.374 | 750.489 | 19.052 | unsupported |
| s3-ternary-2560x2560-b1 | 2.340 | 0.629 | 757.181 | 25.121 | 0.604 |
| s3-ternary-2560x2560-b4 | 3.391 | 2.568 | 814.268 | 47.992 | 2.551 |
| s3-pentary-2560x2560-b1 | 8.048 | 2.321 | 931.824 | 37.881 | unsupported |
| s3-pentary-2560x2560-b4 | 8.729 | 2.391 | 880.175 | 55.351 | unsupported |
| s3-ternary-6912x2560-b1 | 8.465 | 3.958 | 1140.756 | 83.474 | 1.510 |
| s3-ternary-6912x2560-b4 | 9.281 | 9.685 | 1182.655 | 132.670 | 6.652 |
| s3-pentary-6912x2560-b1 | 3.717 | 1.880 | 1165.842 | 104.113 | unsupported |
| s3-pentary-6912x2560-b4 | 11.093 | 5.410 | 1189.469 | 147.933 | unsupported |
| s3-ternary-2560x6912-b1 | 4.075 | 2.349 | 1129.904 | 83.505 | 1.717 |
| s3-ternary-2560x6912-b4 | 6.774 | 5.206 | 1075.905 | 134.078 | 6.254 |
| s3-pentary-2560x6912-b1 | 4.222 | 2.161 | 1187.950 | 107.779 | unsupported |
| s3-pentary-2560x6912-b4 | 9.715 | 7.534 | 1188.242 | 159.130 | unsupported |

**Interpretation.** GPU warm is faster than the unoptimized packed CPU reference for
all 16 shapes. Against the exact optimized ternary AVX2 comparator, GPU has the lower
observed median in only two of eight: 1024×1024 B4 (1.27×) and 2560×6912 B4 (1.20×).
CPU has the lower median in the remaining six (two are near ties). Pentary has no
equivalently optimized CPU comparator; do not claim architectural GPU superiority.

Across shape medians, logical preparation is 62.8–651.7 ms, cold context/module init
301.4–524.1 ms, close 140.4–164.4 ms. Measured whole-pair wall 685.4–1189.5 ms.
The component sum to first result (preparation + init + API) is 547.8–1039.4 ms;
it is not a separately timed full process wall. These costs dominate small workloads.
Three exploratory repeats are insufficient for a robust tail latency or production
threshold. E30 should retain optimized CPU first, consider GPU only for explicitly
measured amortized reuse and supported shapes, and test longer retained-context
execution under separately reviewed bounded resource and thermal gates.

[Consolidated timing receipt](../qualification/e28-external-supervisor/fixtures/e29-matrix-timing-receipt.json)
SHA256 fcc305c56618b02781604fb0405fbc1617feab3988119c3dbf03b24e32fd8fba.
[All 48 exact original client receipts (gzip JSONL)](../qualification/e28-external-supervisor/fixtures/e29-matrix-client-receipts.jsonl.gz)
SHA256 f3ee8098cd903eeec3f28e0a22d34bcf3982b853b4e2960746a4020cd5f201f0.
The archive contains both actual output buffers and every timing/guard/custody witness,
with original per-receipt SHA in the consolidated index. Revalidation script
[e29-consolidate-matrix.py](../qualification/e28-external-supervisor/tools/e29-consolidate-matrix.py).
No additional GPU grant or production activation is implied.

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

Historical preregistration above is superseded by the measured E29 receipt and
[E30 device-selection design](e30-device-selection-decision.md); no measured
long-horizon crossover or production dispatch is qualified.

## Final protected raw audit — 2026-12-28 UTC

Owner read-only audit independently validated 48/48 protected paired ledgers,
96 actual launches, 6,266,880 exact output bytes and 2,800 raw sensor frames.
All raw hashes and reconstructed wire match the indexed client bytes; no
extra/missing ledger entries, no flagged records in captured kernel windows.
Peaks: 70.12 C, 22.32 W, 73 MiB, 181 ms raw sensor gap. No case issues.
Independent idle-streak journal export timed out; status UNKNOWN, not zero
actual idle streaks. Relative thermal/power baseline not independently
derivable from the export; original native coordinator verified those gates
and idle return. No new GPU or service action. [Audit receipt](../qualification/e28-external-supervisor/fixtures/e29-protected-raw-audit.json)
SHA256 358dd465bcccf5f4278c16822580d2be3954f3d3216842503b0b4281b397fda3;
[exact owner audit script](../qualification/e28-external-supervisor/tools/e29-audit-protected.py).
E29 completes bounded registered timing qualification; E30 is a design, not
a measured production crossover or automatic selection.

The original matrix index is intentionally immutable: its historical
\`root_bulk_audit\` pending field is superseded by the separate protected audit.
