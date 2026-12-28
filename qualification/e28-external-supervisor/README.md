# E28 external GPU safety supervisor

Offline policy for an outer supervisor. It is not inside a CUDA client and it
does not replace the static live hold.

`LIVE_SUPERVISION_ENABLED` is false. `run_live` returns before any host
command. Tests inject a clock, thermal and journal probes, and a worker
control. They do not call `nvidia-smi`, `journalctl`, or the GPU.

The policy is exercised only with injected mocks. It does not implement
host-process adapters or a hard watchdog. Synchronous trait calls can block;
post-return budget checks reject overruns but cannot interrupt them. A real
adapter must enforce each I/O deadline, native process identity and reaping,
and positive journal cursor continuity before separately authorized live use.

The proposed policy:

- A total budget of 60 seconds and a post-launch case budget of 5 seconds.
  Expiry asks the worker to exit, waits about one second, and kills it only
  if it is still alive. An unreaped worker requires owner recovery. A stuck
  driver can outlive the client. Launch permission counts against the case
  budget from before the grant call; attempted starts with uncertain outcome
  require cleanup. Success requires independently witnessed reaped exit code 0,
  not merely a process reported absent.
- A thermal sample at least every 200 ms for the life of the worker. The
  sample must name PCI `00000000:01:00.0` and compute capability `7.5`, with
  a finite temperature at or above 0 C. A gap, a probe failure, a temperature
  at or above 75 C, or a rise of 10 C from the first sample fails the session.
- A positive current-boot kernel journal witness before the worker starts:
  one kernel record whose boot id matches the native boot id and whose cursor
  is non-empty. An empty read is a failure. Later reads fail on command
  errors, 1001 or more lines, or `Xid`, `NVRM`, `AER`, `PCIe`, `ACPI`, or
  `fallen off`.
- Cleanup errors, a non-zero live-byte count, a non-zero/unobserved reaped exit,
  or a bad worker status do not fall back to another device or to a retry.
  The trusted caller specifies an exact JobBinding (session, fixture, PCI,
  expected output SHA-256 and launch count); any different worker receipt
  is rejected. The default binding is synthetic offline-only. Future real
  adapters must establish these fields from verified execution rather than
  trusting an unauthenticated worker declaration.

The packed backend is not production-ready. `PRODUCTION_READY` is false.

```sh
cargo test --offline --manifest-path qualification/e28-external-supervisor/Cargo.toml
cargo fmt --check --all --manifest-path qualification/e28-external-supervisor/Cargo.toml
cargo clippy --offline --all-targets --manifest-path qualification/e28-external-supervisor/Cargo.toml -- -D warnings
```

## Direct-child lifecycle primitive (offline only)

The `process::BoundedChild` primitive uses the OS-owned child handle,
monotonic deadlines, nonblocking `try_wait`, explicit force-stop and bounded
reaping. Tests launch only direct harmless executables (true, false, sleep),
not shells, GPU binaries or host probes. A deadline is never a numerical
PASS, and an unreaped process is owner recovery. Standard streams are null
for this slice; worker IPC and bounded output capture, graceful stop protocol,
proof of process-tree containment, real telemetry and actual CUDA integration
remain separate. Synchronous OS calls cannot be forcibly interrupted by this
primitive. `run_live` remains statically held; no activation is authorized.

## Offline real-worker IPC

The Unix-stream adapter uses a one-shot JOB/READY/GO/RESULT protocol with
bounded nonblocking reads, exact admitted binding, actual EOF and process
exit witness. Real Linux fixtures only run the checked-in harmless Python
worker, with synthetic probes. No shell, CUDA, driver or host telemetry.
Malformed, oversized, premature and trailing data deny success. The
protocol is not authentication of a malicious worker; trusted code and
independent numerical evidence remain required. Direct-child containment
only, no descendants, no arbitrary live admission. The live source hold and
production hold remain false.

## Offline bounded telemetry evidence adapters

Direct-command capture uses separate nonblocking Unix streams, fixed byte
caps, exact zero exit, both EOFs, empty stderr, monotonic deadline and
explicit cleanup. Trusted direct children only, no descendant containment.
Text-only journal export requires an independently supplied native boot ID,
positive kernel record, exact inclusive anchor, unique cursors and
nondecreasing monotonic timestamps. Broken continuity poisons the session.
Anchor-only is valid only for a complete inclusive read. Thermal CSV
requires one finite, identified sample. Fixtures do not establish actual
journal access, completeness, cadence, native boot collection or GPU
safety. A native collector must still prove those properties and process
containment. No live commands or activation are enabled.

## Native collector projection (offline, live hold)

The collector consumes the independent native boot UUID, one current-boot
kernel anchor, exact inclusive delta and one fixed PCI thermal sample.
The observation sequence shares one monotonic deadline and a poisoned
session cannot restart. A scheduling reserve starts the next observation
before the hard cadence limit; it must be strictly smaller than that limit.
A probe cleanup fault requires owner recovery even before worker startup.
The fixed host source is held by the existing static constant and is not
called by offline tests. Command semantics are based on systemd's
[journalctl reference](https://www.freedesktop.org/software/systemd/man/255/journalctl.html)
and [export format](https://wiki.freedesktop.org/Software/systemd/export/).
The inclusive cursor and unlimited line query avoid a silent tail
selection; bounded capture refuses excessive output. Positive anchor does
not prove journald retained every event. Complete host preflight, independent
journal access and loss continuity, cadence on the real host, and an
owner-approved process containment mechanism remain unqualified.
No process group is treated as a complete containment boundary, and no
cgroup or service is created by this slice.

## Owner-run transient user cgroup qualification (2026-12-26)

On Ubuntu Gold, the owner independently executed the checked-in qualification
tool using the ordinary UID 1000 SSH session and existing user systemd
manager. Bootstrap's service context has no delegated cgroup subtree or
available user manager; that boundary was not modified.

* Script SHA-256: `da3a9ff472811cd1bf6e1125d9e44f63235790649e66f2bd3c526d4a433a02d2`.
* Owner receipt SHA-256: `2c92da5f65953638eca342a72d096f1537ca5fc1c7e49617f6b53f726ea61ceb`.
* Parser self-test: PASS. Explicit stop: PASS. Runtime timeout: PASS.
* Both transient units had three independently identified PID/start-tick
  members, separate descendant sessions, and a SIGTERM-ignoring grandchild.
  Both exact cgroups were removed and all six original process identities
  disappeared. The explicit stop exercised forced cleanup after the stop
  timeout; the autonomous timeout additionally recorded the same invocation
  with systemd Result=timeout and MainPID=0. Neither run used CUDA or changed
  a production service.

Run the parser self-test without any service-manager access:

```sh
/usr/bin/python3 -I -B qualification/e28-external-supervisor/tools/qualify-process-tree.py --selftest
```

The separate `--qualify` option creates two harmless, uniquely named,
disposable user-systemd units and is intended for an explicitly authorized
owner session (no sudo). This is a native containment fixture for trusted
process trees, not a defense against malicious same-UID cgroup migration.
It does not implement a managed worker IPC adapter or attest successful
worker exit, live telemetry, GPU correctness, or production readiness.
The Rust supervisor and GPU admission holds remain unchanged. No live
qualification, master merge, or deployment is implied by this result.

## Managed worker IPC native qualification fixture (2026-12-26)

The owner executed five synthetic worker cases in disposable user-systemd
services on Ubuntu Gold, without sudo, using the existing IPC fixture.
The parent verifies Unix peer credentials against the exact unit MainPID,
invocation, cgroup and PID/start-time identity before granting the job.
Success requires an exact RESULT frame, actual EOF, the matching manager
ExecMainPID and exited/zero status, followed by independently verified cgroup
cleanup. Neither the wrapper's exit nor a worker-declared PASS is enough.

| Case | Outcome |
| --- | --- |
| Valid binding, EOF and manager exit 0 | Accepted |
| Valid result, manager exit 7 | Rejected |
| Result before READY/GO | Rejected; no launch granted |
| Trailing frame | Rejected |
| Stall with independently identified detached SIGTERM-ignoring child | Rejected; manager timeout |

All five cgroups were removed; all exact observed process identities
disappeared. Script SHA-256:
`6ccf8a8f61dccdf7f08f5a9addd4404a5244db1e3bdeb69ed4c9042fcaa04979`.
Owner receipt SHA-256:
`feeb946e3947a8773a48ced2499401eb104e50130c325dd4a1a4165df97d65f1`.
The checked-in tool is byte-identical to the owner-qualified candidate.
Its parser/IPC self-test runs without service-manager access:

```sh
/usr/bin/python3 -I -B qualification/e28-external-supervisor/tools/qualify-contained-ipc.py --selftest
```

For a separately authorized owner-run qualification, stage this tool,
`tools/qualify-process-tree.py` and `tests/fixtures/worker.py` together into
a private disposable directory, verify all three hashes, and use
`--qualify`. The harness pins both helper and fixture bytes. It does not
accept arbitrary executable paths and does not invoke CUDA. This proves
the native IPC/containment acceptance route for trusted fixtures; it is
not an integrated Rust Worker implementation, hard telemetry watchdog or
production readiness attestation. The static holds remain unchanged.

## Rust managed-fixture IPC adapter

The one-shot IPC adapter has a separate trusted managed-fixture relay mode.
It preserves the direct worker protocol, with one additional terminal
`CONTAINED <invocation> <pid> <start-ticks> <empty|removed> ZERO` frame
produced only by the trusted relay, after independent manager exit and
process-tree cleanup checks. The inner worker cannot append this frame:
its stream is validated separately. An ordinary reaped relay, absent or
malformed containment witness, or nonzero relay exit does not establish
worker exit. The policy marks recovery required and never retries. The
relay's own lifetime is not a proof of inner service cleanup; the unit has
an independent runtime timeout, and an interrupted relay without a
positive receipt remains owner recovery.

The checked-in Python relay is fixture-only and accepts a fixed synthetic
mode, not an arbitrary command. It pins the existing acceptance harness,
which pins the worker and process-tree helper. No GPU, real telemetry,
production admission, or live entry is enabled. The normal Rust suite
exercises synthetic relay and malformed witness cases. The explicit
ignored owner-only test stages the four exact fixture files together
(relay, native contained IPC harness, process-tree helper and worker.py),
then exercises the managed relay using the user systemd manager and
synthetic probes. Neither fixture establishes protection from malicious
same-UID processes or a bounded live telemetry watchdog.

## Exact statically held CUDA ELF admission fixture

A separate owner-only test binds the actual-values revision of the optional
CUDA worker from signed loader commit
`885988c79b9f1ff9e46aefb10f53486f93f85853` to its exact built ELF SHA-256
`34d0225b84e085289226377f2d65be733d9687a3ff7c01cfd4bda7117b43b2f0`.
The 6,378,160-byte debug ELF is staged as single-link, owner-private
mode 0500. The fixed launcher validates the open file descriptor, then
uses fd-based exec (no subsequent path lookup) after manager invocation,
peer PID/start-tick and cgroup identity have been checked. This is
trusted owner custody, not a boundary against malicious same-UID writes.

The static hold must exit 1, with zero stdout and exactly
`LIVE_QUALIFICATION_DISABLED` on stderr. The manager's exact ExecMainPID,
exit code, EOF and empty/removed cgroup are independently witnessed.
The outer Rust policy must deny GO and cannot claim worker success.
The separate retained admission receipt distinguishes expected native
cleanup from an unproven protocol success. No actual GPU work, launch
grant, live admission, or production change is authorized by this fixture.
The executable is not rebuilt or checked into Git; a different binary
requires a separate identity and qualification.

## Stage 0 read-only preflight

`tools/stage0-preflight.py --selftest` is offline. Its separately
owner-run `--collect` mode inventories the fixed Gold device via
read-only NVIDIA-SMI queries, CUDA/driver and PCI/compute identity,
VRAM/power/temperature/utilization, process list, throttle flags, AC
power, host RAM/disk and current-boot kernel journal evidence.
Raw stdout/stderr and JSON receipt remain in a private scratch
directory. Missing fields, driver drift, non-idle GPU, recent flagged
kernel lines or insufficient evidence require review rather than
granting admission. This snapshot is not a continuous telemetry
qualification and cannot authorize a live run. The exact candidate
admission, owner-named time window, confirmed numerical limits and
all scope prerequisites are still required.

### Persistent thermal sensor feasibility (owner-only, no compute)

The first native cadence attempt with one process per observation failed closed
before worker startup: the thermal command exceeded the shared 150 ms
observation deadline and the 100 ms cleanup budget. Exact cleanup was not
witnessed in that attempt. A later owner process inventory found no remaining
sensor process or flagged kernel output. The failure is not a numerical or
GPU-workload result.

The separate `tools/qualify-sensor-stream.py --qualify` feasibility harness
runs a single fixed read-only `nvidia-smi` command in an ephemeral user-systemd
cgroup, after positive current-boot journal access and exact process identity
admission. It separates a bounded 5 s cold start from a 100 ms sampling loop,
requires 30 fresh observations with at most 200 ms inter-arrival gaps,
rejects invalid identity, stale or buffered samples and thermal excursions,
and checks exact cgroup cleanup and inclusive journal continuity at the end.
The `--selftest` mode is offline. No CUDA context or compute worker is created.
Do not invoke the native mode without an explicit owner-approved window.

On Ubuntu Gold on 2026-12-26 UTC, the owner-run stream test independently
verified 30 observations, 1976.734 ms cold start, 106.330 ms maximum sample gap,
59.12–59.50 C, 32/32 raw artifact hashes and exact PID/cgroup removal.
The kernel delta contained the unchanged anchor only. Receipt SHA-256:
`817cef025208e0b43ba086008c2179a5022e404671ad7f74a2d08ea0f6c031dc`.
Test script SHA-256: `e3e61f700b61d8ecf065e43e7b104455e623af0639d50720f33ef898fbeb4a17`.

This is idle-host stream feasibility, not independent continuous journal or
hard watchdog qualification. It does not prove freshness under load or immunity
to host freeze. A future Rust adapter must qualify independent observation
deadlines, startup/steady-state separation, kernel continuity throughout the
run and bounded exact cleanup, without changing either production hold.

### Rust persistent stream adapter (offline contract)

`thermal_stream` accepts only an independently admitted Unix stream, separates at-most-five-second warmup from the 200 ms steady-state deadline, validates UTC sample time and monotonic receipt cadence, rejects buffered batches, missing/duplicate/stale timestamps, disconnection and thermal limits. `PersistentSource` replaces only the native thermal query; boot and inclusive journal remain unchanged. No host executable is launched here, no fallback to per-sample commands, no live/production gate change. The explicitly ignored owner-only `owner_persistent_policy_no_compute` case exercises the existing NativeCollector, real fixed kernel journal queries, the managed sensor stream and policy against a harmless stalled Python worker. The pinned `qualify-persistent-policy.py` relay binds the sensor to its exact transient unit, peer PID/start ticks and cgroup, forwards bounded bytes, and independently observes teardown. Both the synthetic worker deadline/reap and sensor cgroup cleanup must pass. Any gap or driver error fails closed without automatic retry. This is still not live CUDA qualification or production admission.

The first integrated owner run reached fresh thermal data (103.853 ms gap) but exhausted the shared 150 ms observation reserve during the final boot witness after a 45.615 ms journal delta. It correctly refused worker startup; exact sensor cleanup was verified. The qualification fixture now reserves 180 ms *within the unchanged 200 ms cadence*, starting observation earlier. The 200 ms sample deadline, 75 C limit, 10 C rise limit, five-second case and all failure/cleanup semantics remain unchanged.

The second integrated owner trace reached the expected case deadline, synthetic worker reaped via SIGKILL, 51 accepted policy samples, 53 stream frames (warmup plus one frame read but refused at the deadline), maximum gap 105.133 ms, and exact managed sensor cleanup. The overly strict test accounting and relay close classification failed; test assertions now permit exactly one final uncounted frame after the expected deadline, and classify orderly EOF versus reset without treating either as policy success. The Rust test must exit zero and the exact sensor cleanup must still pass.

### Exact held CUDA worker with persistent managed telemetry

Owner-only `qualify-persistent-policy.py --qualify-held` stages the exact previously qualified held executable and helper hashes. The Rust policy uses the real ternary fixture binding (independent little-endian i64 CPU digest), a warmed managed sensor and native inclusive journal. A healthy sensor is not authorization: the exact held binary must still refuse before READY, no JOB/GO forwarded, no CUDA work, no successful outer worker receipt. Independent held worker PID/cgroup/exit evidence and sensor cleanup are both mandatory. The trusted test does not activate or qualify an unheld worker.

### Managed numerical output contract, CPU-only positive GO

The distinct numerical fixture adapter independently recomputes the two tiny scalar output vectors and requires their exact pinned LE-i64 digest in JOB, a canonical actual `VALUES` line after RESULT, exact containment witness, EOF and reaped zero relay. No legacy-result fallback. Missing, altered, duplicate, noncanonical values or nonzero exit cannot authorize numerical success. The owner-only managed CPU substitute exercises the real telemetry/journal and actual positive protocol GO without CUDA. Its independent relay records the CPU values, native exit/containment and exact wire; this is a CPU fixture proof, not a GPU result or live authorization.


### First real GPU checkpoint: candidate identity and numerical proof

Updated held artifact pin: source `885988c79b9f1ff9e46aefb10f53486f93f85853`,
optional crate tree `82ca98346d047048f44e6ce9c55e071fcd3f944d`, exact
worker source SHA256 `ad9e2cd142cf6e82b779751a8d9ed8f59f0fd9f294a1bccd855d7eb1e67639ca`,
loader source SHA256 `61dd732da4ef1ac962e60f5e925e0859d15c3843f3408b43241830414aeccbaa`,
PTX SHA256 `1676e8064ef2e1db6d7fed6e73171b4470d51bc85b013dd8e15a199e3e44e168`.
Prior held artifact results at supervisor commit a1ea3c081a8ca1f1706fa6e2d4b6b882d12d71b7
remain historical; they are not reused as evidence for the updated ELF.

The two fixed fixtures are B=1, K=4, ternary M=2 and pentary M=1.
For each prefix of length n <= 4, absolute sum <= 128*n or 256*n,
respectively (max 512 and 1024). Both signed operands are widened to i64
before `mul.lo.s64`; all accumulation uses `add.s64`, no i16/i32
partial sum, saturation or float conversion. Each output thread stops
at K, ignoring padding digits. Even for the full u32 K domain, the
pentary bound 256*(2^32-1) is below 2^40 and i64 max. This is an
arithmetic bound, not proof of address safety or arbitrary shape support.
Expected vectors [157,40] and [506] are independently computed from
logical weights and signed i8 activations; no performance claim.

This is owner-controlled experimental source in Computing; no Cargo
registry dependencies in the optional loader, private Rust crate and
existing NVIDIA driver interface. D08 project license is unselected;
no external distribution/relicensing or new dependency admission.
The live candidate must have a distinct source/ELF pin and explicit
run-specific approval; the held executable cannot be reclassified.

Next: reuse the already-qualified exact fd/manager admission,
numerical IPC and native supervisor, not additional generic gates.
The first live run is limited to the two fixed fixtures, one launch
per worker, fresh Stage 0 and exclusive idle/AC window, with confirmed
time/temperature/VRAM limits and stop/no-retry policy. Record actual
values, manager exit, device cleanup and pre/post memory/utilization.
The two fixtures only start E28 Stage 1; full E28 remains incomplete.
No actual hardware compute is performed by this change.

### Stage 1 prepared native candidate (no GPU execution)

The owner-built isolated Stage 1 test executable and candidate worker were
verified against the preparation manifests. Supervisor baseline
`d38a6aeefae19b874dbd539efe6738a29670bd5f`, worker signed source
`e4a396612a735787d2c145458c9e56334c998fc3`; worker ELF SHA-256
`02d7446f53f296b03814e6e5921a3ddf5da429ff638c35860e2cc745a6e1c5e5`
(6,686,048 bytes); supervisor test ELF SHA-256
`8932069c376ce3d0d1e77a94aea9aec7ed3495083014f4589165b1f54bd0961a`.
Preparation manifest SHA-256
`afd4eae940b636251f6c0b3deb555574d6e31f5af6d922521f525a945353213e`.
Rust 1.101.0: 50 tests passed, six ignored, formatting and strict Clippy
passed; pure scalar and telemetry checks passed. Both binaries are local
qualification artifacts, not committed. The exact GPU experiment is an
ignored test with a separate owner-only wrapper; ordinary tests and
production gates stay disabled. No GPU launch, live qualification, or
production readiness has been established. Next step: owner-approved
single-use window, two fixed cases only, external supervision and numerical
receipts. No E29/E30 or benchmark claim.

### Expanded sensor pacing correction (no GPU compute)

First owner trial stopped before worker admission: 59.31 C, 11.17 W,
6 MiB, no throttle, but no second sample inside the unchanged 180 ms
observation reserve. Receipt `d571dd9326d230b2a1bfbb2ec07de604980c8fe03db67ddc705f8ce461a71593`,
zero work/GO, exact sensor cleanup. Measured 12 wide samples with 100 ms
loop delay: 183.8–191.6 ms gap, receipt
`d7b868b55d919d63fb0cbcc2ca5dc04478a60dcea2a728ecb6e1cd0f1fb690eb`.
20 ms loop delay: 30 samples, 29.535–113.426 ms gap after cold start;
32 raw hashes, journal continuity and cleanup verified, receipt
`b0cdba344371c6d4c9e3febe229d15a8069c3c59deac5aad3c24d39e3d7ddeb9`.
The relay validates every raw sample and AC, PCI/SM identity and timestamp,
then forwards the newest fresh sample at a 100 ms minimum interval;
no stale/repeated sample or unvalidated skipped frame. Rust's 180 ms
reserve and 200 ms cadence, thermal/resource limits and exact cleanup
are unchanged. Independent pure fixture checks, standard 50 tests,
formatting, Clippy passed; six ignored. Prepared manifest
`aaccba27b8d2868335dc03e6f6ddf8efd6b7c20cd5497d6f2280b307f39c93d8`,
new supervisor ELF `b72dc657814d79a8f5d24158d57194ff2528a62b65c2d57bcb353e915afa3d32`;
worker ELF unchanged. No live authority retained from consumed prior run.

### Requested telemetry and CPU-only integrated rehearsal

Second live attempt stopped before GO: 5 policy samples, six accepted
stream frames, 105.025 ms gap, 17 raw frames and 9 forwarded, exact
CUDA worker admitted but no grant file, no compute, both cgroups removed.
Receipt `6d80c4bfc1724150af0bc12bc14aba704d2e90aa7937cfa987c8e1a3405f7c98`.
A request-response transport now sends one new, fresh frame per explicit
supervisor request while independently checking every raw sensor frame.
Strict existing thermal freshness, cadence, resource, and journal limits
still apply; the ordinary push adapter remains unchanged. The CPU-only
rehearsal selects the existing CPU scalar relay, not CUDA. Full rehearsal
PASS: 13 policy samples, 14 stream frames, max 107.039 ms gap, journal
continuity, `[157,40]`, zero exit and exact cleanup. 43 raw hashes verified;
outer receipt `b67fd4347efe0d104d8abc7c9c51724fb36f3ad9429cca8b3dc6d0e32453adef`,
numerical receipt `60f8e3b7cfa76370bc38d4e2d12ab07a814871ae62dd2788a99e95045b07a44b`.
50 standard tests, fmt, Clippy and pure request checks PASS. Manifest
`1a746bc1fe98b81ebc1eb09e312e856d9cf9a39de27f022dc8efb7315c3b10fa`,
supervisor ELF `9d33cc57b655c36da3fe43d943e07aa0a127b501bc4cddabe9435f5d3779a72b`.
Worker ELF unchanged. No GPU launch or performance claim; a new owner
window is required for actual GPU work.

### Exact launcher blocking handoff correction

Third attempted run: 14 policy samples, 15 accepted frames, 101.319 ms
maximum gap, current journal PASS, Rust sent GO to its relay but no
`gpu-grant.json` exists; relay never forwarded GO to the CUDA worker.
Worker stderr `READ_FAILED`; no validated numerical receipt. Both exact
cgroups removed and both PIDs gone; all 47 raw hashes verified. Receipt
`46666b20a8bf651848b43cc5b976a2e38f114e62b0144f89a6f82055a88a7894`.
Root cause independently reproduced with exact pinned worker, JOB, delay
and STOP only: inherited nonblocking socket caused READY then READ_FAILED;
blocking socket yielded READY, waited for STOP, then LAUNCH_NOT_GRANTED.
Python `settimeout` sets O_NONBLOCK; clear it before duplicating worker
stdin/stdout. New exact launcher regression `test-stage1-launch-no-go.py
--no-go` uses the verified worker ELF, ADMIT/JOB handshake and delayed
STOP; passed READY, wait, no result, exit 1, expected LAUNCH_NOT_GRANTED.
The relay also records bounded failure reasons in isolated evidence when
stderr is unavailable. No GO was sent by these reproductions, no CUDA
work, no weakened protection. Retain the failed live receipt; require a
new owner-specific window and the corrected sealed artifact.

### First two supervised CUDA cases — PASS (2026-12-27 UTC)

The owner-authorized single-use Stage 1 session on Ubuntu Gold ran two
packed SM75 CUDA GEMV fixtures, not the CPU rehearsal. Exact source pins:
supervisor `a3cb712979c73faac8f54edeb588459dcfa48cab`, worker
`e4a396612a735787d2c145458c9e56334c998fc3`; supervisor test ELF SHA-256
`54c3adfafd5a474326170d728c62c8439145e86af3b8bf6b46dcc0affafc9957`,
worker ELF `02d7446f53f296b03814e6e5921a3ddf5da429ff638c35860e2cc745a6e1c5e5`,
prepared manifest `b8aa3b6b28249b3b58f4343d345f50d6cc2e4cd02bc761e330f5ee63a13ee993`.
The corrected launcher passed the delayed STOP/no-GO regression and
50 offline Rust tests, six ignored; strict Clippy and formatting passed.

Host: GTX 1650 Max-Q, SM 7.5, 4096 MiB, driver 620.73.04,
Ubuntu 24.04.5 LTS kernel 6.8.0-155; AC connected.

| Case | Actual = independent i64 oracle | Policy samples / frames | Max accepted gap | Peak observed C / W / MiB | Exit / cleanup |
| --- | --- | --- | --- | --- | --- |
| Ternary 2x4, signed i8 | [157, 40] | 30 / 31 | 105.846 ms | 61.19 / 18.53 / 65 | 0 / PASS |
| Pentary 1x4, signed extrema | [506] | 28 / 29 | 106.853 ms | 62.22 / 18.44 / 67 | 0 / PASS |

Independent scalar dot products and little-endian i64 output hashes match
both job bindings. Each case has an actual CUDA grant, exact executable
pin, matching admission and manager invocation, zero worker and supervisor
exit, empty worker stderr, and independently verified absent exact PIDs
and removed worker/sensor cgroups. 97 + 91 raw file hashes verified,
including numerical and wire hashes; 48 + 46 raw sensor samples, no
observed active fault flags. Before/after checks on the same boot had no
issues or flagged kernel records, idle VRAM returned to 6 MiB and CUDA
processes were absent after each case. These transient sampled peaks do
not establish sustained thermal behavior or performance.

| Case | Outer receipt SHA-256 | Numerical receipt SHA-256 |
| --- | --- | --- |
| Ternary | `eb765cbbd5b7da5edc84f7a3d20239d341191be1d934179b32931fc244b53fd1` | `bba925812815303f8ba07d6f6ec5f12f3aa13fa5b834e555020683d447ad2013` |
| Pentary | `02dd8a94161e399c96909d431975aecc333e1bd213e9826658cf114b99864334` | `3c87d6412f7f27290c021ef48248b2dad207ba6a2343684fa791cfa7387d114e` |

Raw receipts remain in the owner-controlled qualification directory;
this is a verified digest receipt, not a public raw-log archive.
Status: `E28_FIRST_TWO_GPU_CASES_PASS_NOT_FULL_QUALIFICATION`.
No performance claim (1.984 s / 1.883 s supervisor intervals are not
kernel timings). E28 remains in progress: next extend the bounded matrix
with GEMM/batches, packed tails, zero/invalid shape/codes and bounds,
repeatability and exact CPU oracle checks, separating offline negative
fixtures from actual GPU work. E29 paired timings and E30 selection remain
HOLD; no production readiness, runtime activation, or new GPU grant.

### E28 remaining matrix preregistration (offline only)

The original scope in `docs/e28-gpu-correctness-scope.md` defines Stage 1
as all golden/tiny cases; only G1/G2 have actual GPU witnesses so far.
`fixtures/e28-matrix-v1.json` now freezes 145 logical positive/empty cases:
23 Stage 1 (two witnessed), 122 Stage 2, 17 offline negative requirements.
It includes all G1–G8 unit-scale/partial vectors, the 81,280 saturation
regression, all signed-byte activations at K=1, every valid ternary and
pentary byte code, small tuples, and independent B/M/K edge sweeps for both
alphabets, constant extrema at K=640/4096, sparse/zero and seeded full-range
cases. Inputs and packed bytes are independently derived and hashed; Y is
exact little-endian i64. Seven offline Python tests verify manifest drift,
golden hashes, round-trips and neutral padding, every oracle element, batch
independence, sign symmetry (negate weights), split-K additivity, and
fail-closed full-output validation. Manifest SHA-256
`c206639742e9312dc8063e70b2d12d680a35f98723caa17acb3a86104461ab08`;
portable fixture binary SHA-256
`e334a88aa94f7ee3ac89731d23567b5db1df8ea58572458dcf73560dd784a7cf`.
The largest expected device allocation including proposed canaries here is
10,565 bytes. Stage 2 proposes three repeats per case, subject to fresh
owner limits; Stage 3 larger shapes are deferred. No new device execution.

`tools/qualify-stage2-matrix-offline.sh` builds the root CPU-only Rust oracle
in an isolated exact loader archive and compares every packed/output byte
for the 145 fixtures. It also runs the existing root tests; no optional
CUDA binary or ignored test. Script syntax and Python checks PASS. Owner SSH Rust 1.101.0 CPU-only run
PASS on 2026-12-27 UTC: all 145 packed payload and i64 output vectors
matched exactly; standalone matrix test plus 31 tests in the full root
suite (18 backend, 12 oracle, 1 matrix), zero failures/ignored. All 103
tracked bytes in the exact loader archive at
`2fcf52a61b3977bbc9c9f1f4bae4a2ae1ac1e9ff` verified independently. Rust
log SHA-256 `39efef8615436f03800e2875e188bd065b99b1c6d71152e3c99ac3995cd4bb2e`,
Python log `72d027fa67c023916a84534a00fc59e0e923c8ed8281e3e98c62cd0f7ef0e27d`.
No GPU run during that offline matrix check. The separate guarded live status below is the current evidence.

Candidate engineering: 85 cases have manageable inline outputs, 58
require bounded full-output receipt transport, and two require no provider
invocation. Output canaries are now implemented in PR #32, with both
guard regions included in the allocation cap and verified prior to result;
the 13-case guarded inline worker and managed supervisor are in PRs #32
and #33. Full-output transport remains unimplemented. Keep exact
thermal/journal/deadline and reaping controls, default hold, no fallback on
faults, one case per contained worker. No stage escalation when a mandatory
receipt is missing. E29 and E30 remain not started.

### Guarded inline Stage 1 IPC (offline candidate; not authorized)
The guarded IPC mode admits only the 13 inline cases of matrix v1 and the new
fixed session `e28-gold-stage1-inline-guarded-v1`. It checks the complete
expected i64 frame and exactly one canonical `GUARDS 1` before containment
and zero exit; missing, extra, noncanonical, or zero guard frames are rejected.
The native relay independently verifies matrix/generator hashes and scalar
outputs, binds the exact candidate ELF to the signed worker commit, and
records the canonical guard witness. The owner runner validates this receipt.
A separately qualified owner bundle and a fresh explicit run window remain
required. No GPU launch or production activation is authorized.

### Guarded batch A preflight timing correction (held)
Two real guarded numerical cases passed with exact values, GUARDS 1 and idle
return. G3 stopped before worker start/GO: the first observation's delta
journal read reached its 180ms deadline after a 169ms raw native frame gap.
No numerical fault was observed. The guarded first policy sample may consume
the independently validated warmup sample once, only if both actual arrival
and native timestamp are at most 100ms old. Do not update the arrival or
observation count, and require strictly newer frames for every later
observation, particularly the forced observation before GO. Preserve the
180ms observation deadline, 200ms cadence, kernel cursor continuity, all
thermal/resource/cleanup gates, and no automatic retry. Unusable warmup
evidence poisons the stream; no fallback or relaxed timing.

### Guarded preanchor recovery and no-compute rehearsal
The G3 retry stopped before worker start: one native frame was timestamped
about 161 ms before the completed boot/anchor/boot sequence. The extra
100ms native startup limit was unnecessarily stricter than the original
200ms native timestamp limit. Capture the current-boot anchor under its
own 180ms deadline before connecting the sensor; retain its inclusive
cursor through warmup and recheck boot in the first policy observation.
The first sample still must be consumed within 100ms of actual arrival
and the existing 200ms native age limit, with no advance of last/observations.
All subsequent fresh-frame, 180ms observation, 200ms cadence, kernel,
thermal and resource limits remain unchanged. A guarded CPU-only G3
rehearsal uses the same policy, sensor and wire validation but a separate
CPU-only relay and explicitly synthetic guard. It provides no GPU result
or CUDA guard evidence. Run it before any new compute window.


### Guarded batch A — five distinct cases pass (2026-12-27 UTC)

Worker signed commit `e80022ad35b718a04b1f3b53b18ccb9dcbbb7005`,
ELF SHA256 `21d4cf8ded6a3cbe0cdcd18cd784211ea7c6d47eac312b8a2ee1b90b9bf93c02`.
The first two cases ran under supervisor `16775e746e753e6cc8a77b47e5b633e0e85420af`;
the three additional cases ran under the preanchor-corrected supervisor
`9ebf186414c20cf9346316a37778f9d4000952d0` (test ELF
`af275ad75812145b2b7566b75253cf6857b54f0421da748b0de2952c5ad3881a`).
The preanchor revision passed a separate native-sensor G3 CPU-only rehearsal
(36 frames, max gap 105.731ms, 113 raw hashes, no GPU grant; receipt
`fc3701045e559d26bd4369d4f024b97e6261942e3b21016012f7b9291ee10a5b`).
All five real executions match the independently pinned i64 oracle,
report exactly GUARDS 1, one launch, zero live bytes/exit, no errors,
verified sensor and worker cleanup, and idle return at 6 MiB/0% GPU util.
No GPU result is claimed for pre-GO failures or the CPU rehearsal.

| Case | Actual signed i64 output | Max observation gap | Receipt SHA256 |
| --- | --- | --- | --- |
| e28-ternary-first | [157,40] | 104.945ms | `edae63d1f04a0b3db1c0c3fea35caaba2ed333c8a88632da9d912a5dc6afa7f3` |
| e28-pentary-extreme | [506] | 98.940ms | `a9961ac008dde0f49cf7140481c445703b5c28dfd91ca26390ea0a37204e4f78` |
| g3-batched-ternary | [-255,127,18,-13] | 98.977ms | `622237d18230fd4b1eaf6008eaf31686ada65a2e18af0c4ed74823468a202cbc` |
| g5-ternary-negative | [81920] | 107.491ms | `efb5d032487c6de58f4379ae42a5754762ef839725cd66d30cfd62b43683760d` |
| g6-ternary-tail | [-40,-98,-47,-69,69,-23,-81,-64,-52,52,-6,-64,-81,-35,35] | 150.045ms | `6ca616fbc32859992607473709429c8c9758ac4584dcef94bf7a5d5ca3547cce` |

All 248 recorded raw hashes for the first two guarded passes and 318
for the latter three were independently verified. In the latter three,
maximum temperature was 64.0 C, peak VRAM 65 MiB and peak power 18.62 W.
Exact original compile-tree manifest SHA256
`3309f023f411e0dd2f5eca8fdff4c61dd544dc00334cb8477b704a527671e4ef`
was verified before execution and after receipt collection.
Numerical receipt hashes, respectively for G3/G5/G6:
`0921821adc7d78042b97144abe335e788c06d95beb24f569055e9ee22704ce8b`,
`c75071e56f73243db6da591623fea1a0536c8f881cd951807f918ba60dc98ee8`,
`0e8b4c159403b45582c3ae7240748296250e1babf19c0c2b05d4f4fbfaae92f9`.

**Coverage, not completion:** 5/13 inline Stage 1 compute cases (38%);
5/21 total Stage 1 compute cases (24%), plus 2 no-launch CPU contract
cases verified offline. Eight remaining inline and eight full-output
Stage 1 compute cases pending; Stage 2 0/122 GPU; Stage 3 not started.
All 145 CPU matrix entries passed. Immutable original fixture manifest
status labels are planning/historical and are not rewritten, because the
exact manifest digest is a live binding. The two owner windows are
consumed; no automatic retry or production activation. Next: remaining
eight inline cases in small fresh owner-authorized batches; then bounded
full-output protocol, then Stage 2, then E29 paired timing and E30
selection. No throughput claim follows from these correctness results.


### Guarded batches B1/B2 — all 13 inline cases pass (2026-12-27 UTC)

Eight further distinct GPU cases passed sequentially on the same pinned
worker `e80022ad35b718a04b1f3b53b18ccb9dcbbb7005` and supervisor
`9ebf186414c20cf9346316a37778f9d4000952d0` (exact compile-tree
manifest `3309f023f411e0dd2f5eca8fdff4c61dd544dc00334cb8477b704a527671e4ef`
rechecked before every case and after collection).
Both owner batches completed, with exact native cleanup, guard check,
and idle return for each case.

| Case | Actual output | Gap | Receipt SHA256 |
| --- | --- | --- | --- |
| g4-pentary-partial-0 | [40] | 106.155ms | `6c271771232102d3d524c929eaca76bf3a397f4c1c3a7706b66d0ba27af2cd39` |
| g4-pentary-partial-1 | [124] | 102.205ms | `71f7bfc35f5c9c32de02beb5f1b59808e0ce153cc36f256b0bb12de20ad54c6f` |
| g5-ternary-positive | [81280] | 137.480ms | `29469023b5e4ee8e423fa94d1c86d7c8336f8a4f876c821a2b1d802462b84a25` |
| g5-pentary-negative | [81920] | 139.304ms | `879bcb649505d62095397cebfde0f25b603640ad5aa829957769df3e6b402d69` |
| g7-pentary-tail | [-375,94] | 107.775ms | `5f61b5b4949aa9753dfa2784e98f732a67153c5be046cf981bd7645b71bf545c` |
| g8-zero-k | [0,0,0,0,0,0] | 105.066ms | `cd83fa7ce360f1c42aafc395ec1af9c1737305f73ed94ae6fe136e9003c06c2f` |
| s1-tuples-ternary-k1 | [128,0,-128,-127,0,127] | 124.621ms | `80e592eb83a7bf34ac4e36ee3d88f85eb4b87443ee5ed69cdc4f63a8fa06d2c0` |
| s1-tuples-pentary-k1 | [256,128,0,-128,-256,-254,-127,0,127,254] | 154.235ms | `7713d3ac3104fdcd08fdc2ec712c0ff9e83215ef7131669503163ebc06454c99` |

All 853 B1/B2 raw evidence hashes verified (419+434), plus prior 566
successful guarded-case raw hashes: 1,419 total. Max sampled 67.56 C,
67 MiB VRAM, 18.89 W, gap 154.235 ms; all idle returns at 6 MiB, 0%
utilization. Actual signed i64 outputs, GUARDS 1, exact bounded one launch,
zero live bytes and zero exit, worker/sensor cleanup and journal witnesses
verified. No repeated computation in subsequent evidence collection.

**Current coverage:** 13/13 inline Stage 1 GPU compute PASS (100%);
13/21 all Stage 1 GPU compute cases PASS (62%); two no-launch cases
verified offline, hence 15/23 Stage 1 entries have applicable evidence.
All 145 independent CPU oracle cases pass. Eight exhaustive/full-output
Stage 1 GPU cases remain (two all-activation, two exhaustive packed-code,
four tuple K=2/3 cases). Their actual vectors require independently
qualified bounded full-output transport; no digest-only success.
Stage 2 0/122 GPU; Stage 3 not started. E28 remains open and E29/E30 HOLD.
No performance claim, new runtime, or live/production activation.

### Full-output Stage 1 receiving adapter (offline)
A separate bound full-output session accepts only the eight immutable
exhaustive cases. Before GO the cap remains 512 bytes. After GO only the
full-result phase allows 22,016 bytes inclusive of containment and guard.
The exact canonical little-endian i64 hex frame is compared byte-for-byte
to independently pinned expected bytes, decoded back to actual i64 values,
and accepted only with exact count, GUARDS 1, EOF, containment and zero
exit. Oversize, changed/truncated bytes, noncanonical case/size, old
session, digest, missing guard and nonzero exit are rejected. The actual
native relay binding and independently retained raw output are subsequent
qualification requirements; no GPU run authorized by this change.

### Full-output evidence custody defect (historical runs; requalification HOLD)
All eight GPU full-output numerical vectors matched the independent CPU
oracle byte-for-byte; guards, actual output files, journal logs, policy
acceptance, exact cleanup and idle return succeeded. However, the full
receipt validation assigned its output bytes to the same local variable
as the accumulated sensor bytes. The final write overwrote `sensor.raw`
with the numerical vector in all eight full runs and the full CPU rehearsal.
Their original raw sensor evidence cannot be recovered from the pinned
receipts; preserve those receipts as partial numerical evidence. Do not
count these as complete independent host-telemetry qualification.

The fix separates `sensor_wire` and `actual_output_bytes`, retains the
raw sensor bytes including any trailing partial frame, verifies the number
of validated complete frames, PCI/compute identity, timestamp continuity
and each validated resource/thermal field before accepting a receipt.
A full numerical file identical to the sensor file is explicitly rejected.
Offline regression includes wrong type/count, binary collision, stale or
bad native frame. Requalify CPU rehearsal and only the eight full GPU
cases under a fresh owner window, leaving thirteen prior guarded inline
passes intact. No changes to numerical kernel, thermal limits, wall
budgets, or authorization.


### Stage 1 — all 21 GPU compute cases and two offline no-launch contracts pass (2026-12-27 UTC)

After fixing sensor custody, all eight full-output GPU cases passed again,
under signed supervisor `5b92f372cc771865c0716625ed66c1d83bee4f34`
(test ELF `556673ba697bd9b377898136c522a2fe67f650dbf07bdd9dd809cebafe0d3c46`)
and signed full worker `aa19af8039d5e5ce40e281b05b7733e9b65d7e6e`
(ELF `9e7f5562a48c1e0c72c9d1d75bd5e34fafd88af8b4f49904f908a6850d770aea`).
Exact actual compile-source manifest
`f9b57cafaf8a5aac1e8da063b34809795c9af2a1a181840bf8178c55d83167f2`
verified before each case and after receipt collection. The corrected
native-sensor CPU rehearsal yielded independent 41-frame sensor file
`0b23c60c177e8cc67060a3df671afd7b356d5988a2f1e83ce6d6268f371c388d`
and exact 10,240-byte numerical file; receipt
`af56492b2522ed0c3cc9e616db805c860332c8240a91b4a401f5219048d6c16a`.
The earlier defective full receipts remain historical numerical evidence
only; they are not used to count independent raw sensor proofs.

| Case | Actual i64 elements / bytes | Raw sensor frames | Successful outer receipt SHA256 |
| --- | --- | --- | --- |
| s1-tuples-ternary-k2 | 18 / 144 | 52 | `70d520d9556d99aad41ecbf7e5c4284086007bd5150c8e1be31e5ccf7ef0dc28` |
| s1-tuples-ternary-k3 | 54 / 432 | 40 | `9db07dd143a6d4478b89db0c656722665f8670f39aac2f39a97ac2333853d098` |
| s1-exhaustive-codes-ternary | 486 / 3888 | 44 | `6a9c5a2beb1cdc236c36a8b4e1816f0d741d5acf0a890cd28ce0b71865615bcf` |
| s1-k1-all-ternary | 768 / 6144 | 40 | `fa34a368e4af1ca01c9964f4cfd8c0359b88e18c348ce073069aed702e75c11b` |
| s1-tuples-pentary-k2 | 50 / 400 | 45 | `3ea50777f8092dba4294230d867131c3585b0b58d2e2feb5b7ef67823248b6de` |
| s1-tuples-pentary-k3 | 250 / 2000 | 52 | `d26dd3e3fe42a085627222155051690b780a05c69e97a319849dd8ca90289c84` |
| s1-exhaustive-codes-pentary | 250 / 2000 | 41 | `f77a614c5f2bc1c2c22cc954dc2cb487aaa3986e2d23263e8198e1ec3ddd9716` |
| s1-k1-all-pentary | 1280 / 10240 | 50 | `d01f46757e3c3efc29bbcfa392b0b552e54d0138ab3d973a45087c28a884748e` |

All 25,248 actual numerical bytes matched the independent scalar generator
and exact matrix SHA pins, not merely device-provided hashes. All 364
native sensor frames independently decoded/revalidated, separate sensor
capture bytes and receipt hashes checked; 816 raw evidence files verified
(405+411), in addition to 1,419 from the 13 inline successes (2,235 total).
Max sampled 67.84 C, 65 MiB VRAM, 19.42 W, policy max gap 166.304ms.
All eight GUARDS 1, one launch, zero live bytes and exit, kernel journal
continuity, exact worker/sensor cleanup, idle 6 MiB and 0% utilization.

**Stage 1 registered matrix: 23/23 applicable case evidence (21/21
real GPU compute + 2/2 offline no-launch contracts).** All 145 CPU matrix
fixtures pass. Stage 2 is 0/122 GPU, Stage 3 not started, additional
metamorphic/repeat and measured value decisions remain E28/E29/E30 work.
Do not confuse Stage 1 matrix completion with full E28 qualification or a
production-ready backend. The owner windows are consumed, no new GPU
work authorized. Next: qualify generalized Stage 2 input/transport custody,
edge/extrema/sparse cases and required repeats, preferably via a separately
admitted constrained Computing execution profile rather than repeated
interactive SSH. No runtime, driver, or master mutation in this checkpoint.


### Stage 2 — first direct Bootstrap pilot (2026-12-27 UTC)

This checkpoint records the first actual GPU case executed by Bootstrap through
the fixed native coordinator, sensor, and worker identities without an owner
terminal workload command. It is not full E28 qualification or production
readiness. The local CPU capsule and private-role proof passed; Bootstrap
cannot connect directly to the worker or sensor sockets. Exact root-owned
artifact and unit pins were verified. The one-case owner campaign is consumed.

| Evidence | Result |
| --- | --- |
| Registered case / repeat | s2-ternary-b1 / 1 |
| Manifest oracle | [-5, 104, 162] |
| Actual i64le bytes | fbffffffffffffff6800000000000000a200000000000000 |
| Output SHA256 | 0012a04c6e186be297865289a96fe763a2a1bfefa130b277eb4234a8f2cfec16 |
| Raw sensor frames / SHA256 | 58 / 946d6ce883de004aa8c8e6e48d240585f570a5e79dda7bf6ca5d230dc84c84d8 |
| Numerical receipt SHA256 | b14954e4cf60e03d1158fc610e9a0e580b9264afb12b5c0e7baa859486de71b6 |
| Supervisor log SHA256 | ac0f077a3445a5f334fd292b3191c4fc48c18711f683b64a611e8830eab8c347 |
| Exact candidate worker ELF SHA256 | 21716c930218849385ec04a6ee797dbf732cff145a3dd044d3085753e11b7d3d |
| Exact candidate supervisor ELF SHA256 | 59b199b27ee218be079405060c3c15d283af3bd74c1e15f6bcb992b8edfed92e |
| Active profile manifest SHA256 | fc46f00d7747b268490cf3b59ecc57e302703e654bae1ebe8cce357598b6448f |
| Independent Bootstrap result | GPU_STAGE2_CASE_PASS_NOT_FULL_QUALIFICATION |
| Cleanup | Coordinator, sensor and worker cgroups removed; private access denied; zero live connections, one accepted connection per role |
| Elapsed | 7.266 seconds (whole supervised case, not a performance benchmark) |

Worker and supervisor Stage 2 source candidates were built and qualified in
isolated drafts from the signed loader and supervisor bases. All 122 fixed
Stage 2 registrations passed the offline CPU/wire checks; exact candidate
source and native profile packaging still require signed publication and
review. Keep historical Stage 1 source/receipt pins intact. Raw evidence stays
in the protected coordinator evidence store; the hashes above bind the
independently observed result. No GPU retry was made.

**At the pilot checkpoint, registered coverage:** Stage 1 23/23 applicable, Stage 2 1/122
distinct cases, 1/366 required successful runs, 0/122 cases at all three
repeats. Stage 2 metamorphic checks and Stage 3 pending. Next: signed source
publication and bounded four-case campaign; then remaining qualification,
E29 paired transfer-inclusive timing and E30 measured selection.


### Stage 2 — registered GPU matrix complete (2026-12-27 UTC)

The fixed Stage 2 registry is now fully covered: **122/122 distinct cases,
366/366 exact successful GPU runs**, three repeats of every registered case.
The consolidated [matrix receipt](fixtures/e28-stage2-matrix-receipt.json)
(SHA256 `4f31de7ecb9479e9e6c109afbea3f9c415cd7b5d5736324a56c447f8c842aea5`)
records 13 successful campaign scopes, 357,984 exact numerical output bytes,
16,288 sensor samples and 1,098 role cleanup observations. Historical failed or
unadmitted attempts were not credited. The 18-run final campaign completed
18/18 with three role sockets at zero active connections and no lingering
worker. Earlier accepted receipts were checked against protected coordinator
ledgers at owner renewals. The matrix receipt is a sanitized evidence index,
not a replacement for protected raw evidence; the initial pilot is bound to
the existing signed source checkpoint rather than an unavailable client file.

Current validation: CPU oracle 145/145, Stage 1 registered evidence 23/23,
Stage 2 registered matrix 122/122 and 366/366 repeats. This does **not** close
standalone metamorphic checks (batch independence, representable sign symmetry,
split-K additivity, and padding neutrality) or Stage 3 model-shaped correctness.
The matrix cannot establish production readiness or speedup. No runtime change,
new live authorization or master merge follows from this documentation.
E29 and E30 stay on HOLD.

### Stage 2 — standalone metamorphic candidate (offline, 2026-12-27 UTC)

Preregistered 30 fixed fixtures, 18 relation assertions (nine per alphabet),
and 90 proposed guarded launches (three repeats each). This is a separate
cohort, not an extension of the already complete 366-run matrix. Both base
cases per alphabet are rerun within the exact new candidate. The relations
cover batch row independence, W negation including representable -128
activation cases, X negation and joint negation on representable inputs,
split-K at codec-group and 32 boundaries, zero-padding K to 64 and M to
32, and joint K permutation. Padded extra output rows must be zero.

[Manifest](fixtures/e28-metamorphic-v1.json) SHA256
`6a981cc84a355f1fd8ad74dd789893db83e6f5e4c857046d32802d7cad66355f`.
The [generator and relation verifier](tools/stage2-metamorphic.py) and
[negative tests](tools/test-stage2-metamorphic.py) reject missing, duplicate,
corrupt, non-live or unclean supplied receipts. Actual output relations must
be checked for every repeat, not just the per-case CPU hash.

The [candidate table generator](tools/stage2-metamorphic-generate-candidate.py)
adds only fixed fixture entries to disposable archives of loader
`3086137c232594fdd7e164d9f9d15441d38cfa78` and supervisor
`9d208cb9d851d8cbf7de9e7502a9926216c0c0a0`, retaining previous registrations
and their regression tests. The live admission matrix is restricted to the
new cohort. Independent Rust CPU oracle crosscheck of all 30 inputs passed;
four Python offline tests passed; both default and feature-enabled loader
and supervisor test suites, Clippy -D warnings and fmt passed, owner-only
tests excluded. Exact dedicated-role refusal tested without GPU.

| Candidate artifact | SHA256 |
| --- | --- |
| Worker ELF | `92c4b4e20e30c880eb22352786d5a16206e3b078179148c143fa9d8e50086a14` |
| Supervisor ELF | `11b46058de7c6807808890ddbf52b100914ebd26efdfd145a98961d5c8f8eaec` |
| Independent CPU binary fixture | `a9462b57f79f088428ff4f78e7ffe3f131ef7329a59394885057c9670eb62226` |
| Loader offline test/Clippy log | `e32c8bd0f9385083c4b6e981dfcbcbbbda10be12382ecb895a0c2a793fad5926` |
| Supervisor offline test/Clippy log | `ca6b317003cb993ec1ac67ea55eacf57a5d9d67fd7b100041cef7a36f9f8996b` |

At preregistration, live metamorphic progress was **0/90**. No native activation, GPU computation
or owner grant follows from publication. Preserve prior matrix receipts,
thermal/power/journal/containment gates, exact artifact hashes, and current
boot owner admission. E28 remains open.


### Stage 2 — standalone metamorphic live cohort complete (2026-12-27 UTC)

**90/90 GPU runs PASS, 30/30 fixtures, 18/18 relations and 54/54
relation-repeat assertions.** Actual i64 output bytes, rather than only
expected hashes, were independently verified for each repeat using
`verify_outputs`. Both alphabets pass batch independence, sign symmetry
(including representability restrictions), split-K at packing and 32
boundaries, M/K zero-padding, and joint K permutation. Two owner-bounded
campaigns completed 60/60 and 30/30 respectively. All 12,384 numerical
bytes matched the independent CPU reference, 3,757 sensor samples and 270
role cleanup observations retained. The final role sockets had 30 accepts
each, zero active connections, and no lingering worker.

[Consolidated metamorphic receipt](fixtures/e28-metamorphic-receipt.json)
SHA256 `7f33b0263ff523353caa60156d7695336181ba393d398a8a949426f1d48a6c26`.
At this Stage 2 checkpoint both cohorts were complete; subsequent Stage 3 results appear below. No
performance claim or production qualification. E29/E30 stay on HOLD.


### Stage 3 — model-shaped candidate, offline qualification (2026-12-27 UTC)

[Stage 3 manifest](fixtures/e28-stage3-v1.json), SHA256
`e0de07f36eb16543e3f4f43b9ca34ff8610c764e99778f376c0e5b269573433a`.
16 fixtures: 4 model-shaped M×K dimensions (1024×1024, 2560×2560,
6912×2560, 2560×6912), B=1 and B=4, both alphabets. Three repeats each:
48 guarded runs, initially 0/48. Ternary B=4 X/W/Y exactly match historical
E04 synthetic xorshift64 hashes; B=1 is prefix of B=4, pentary is the
independently generated same-seed alphabet variant. No model weights or
quality claim. Independent [C reference](tools/stage3-reference.c) and
[Rust CPU oracle](fixtures/e28-stage3-oracle.rs) agree on all 16 logical
arrays, packed payloads and exact i64 outputs. Maximum planned device bytes
including canaries: 6,134,336 (unchanged 64 MiB cap); maximum raw output
221,184 bytes (27,648 i64 values).

The [fixed candidate generator](tools/stage3-generate-candidate.py)
operates only on isolated archives of loader `3086137c232594fdd7e164d9f9d15441d38cfa78`
and supervisor `1ac727f0179009a659e6c4822eefe5b58dc181ac`. Earlier Stage 2
registrations and regression tests remain intact. The new session has its
own finite output limit; legacy 1,280-value full-output cap remains.
The [held native wire review delta](fixtures/stage3-native-wire-review.patch)
uses a distinct Stage 3 manifest and fixture-only admission. Bounded
socket receive uses peek/consume without consuming the following frame;
the normal request limit remains 65,536 bytes, larger result frames only
under explicit result cap. All 16 synthetic fixed wire cases and rejection
of malformed/truncated/oversize results passed. Real-child synthetic
[maximum-output test](fixtures/stage3-wire-test.rs) uses
[synthetic mock](fixtures/stage3-wire-mock.py), checks 221,184 actual bytes,
mutated/truncated/oversized/wrong count/trailing/nonzero negatives.
No native device or production was invoked.

Offline Rust default and feature-enabled tests, fmt and Clippy -D warnings
passed for loader and supervisor; ignored hardware tests excluded.
Exact feature-enabled binaries retain dedicated-role refusal, no GPU access
in direct invocation. Release optimization is used for CPU input preparation
within existing bounded deadlines; do not interpret offline timings as GPU
performance.

| Evidence | SHA256 |
| --- | --- |
| Worker ELF | `f7d5059de9de746c42aee399362cc53b6881c8a5c72a99f4b844e256ee6a149e` |
| Supervisor ELF | `cfe3f37c14fe99562a61e53d701b3f12a0725a475b1097ce4b91bab40ea06e89` |
| Native wire review delta | `9dccb4d1eef5af80d98bf3fa32de5bd79b328b4bb35fc45e56c47fcb44653b2a` |
| Rust CPU crosscheck log | `4e5e54108840cd51c01b98b31353487b294a45f6cf6d4ccc244c6d407610384c` |
| Loader test/Clippy log | `a750f4c94b56b62800dd2cf286db4c79d3a32c061695ac1f24b465d23e757362` |
| Supervisor test/Clippy log | `e649974ee48b4b7c71a1e6423cffa10450bcb9991bc521c9a3b2278c3a5866ec` |
| Maximum synthetic IPC log | `fbb271f6a1ffaf4d1e54db16d919712a5c1dfd9b1d05b3626fe51560c14b8568` |

First proposed owner grant: six runs (1024×1024 B=1, both alphabets,
three repeats) only. All old thermal, power, journal, cgroup, device
budget and deadline gates preserved; stop on first fault. No runtime
activation follows from this source publication.


### Stage 3 — registered model-shaped GPU exactness complete (2026-12-27 UTC)

16/16 distinct fixtures and **48/48 guarded GPU runs** passed, including
both alphabets at 6912×2560 B=4. All 3,133,440 actual i64 bytes compared
byte-for-byte with independent C reference and Rust CPU hashes, with
2,777 raw sensor samples and 144 role cleanup observations. The pilot
6/6 and final 42/42 scopes are consumed. All role sockets ended with
42 accepts each, zero active connections and no lingering worker.

[Consolidated Stage 3 receipt](fixtures/e28-stage3-receipt.json)
SHA256 `f7e5ac7296652a23c8fa3396d29922ef249032b7e97046a8895461ee5fdedac7`.
Registered E28 numerical coverage is complete: 21 guarded Stage 1 GPU
cases (+2 no-launch), 366 Stage 2 GPU matrix runs, 90 metamorphic runs,
48 Stage 3 GPU runs = 525 successful live compute runs. Historical
failed/unadmitted attempts excluded from this success count and retained
separately. Final protected raw host-safety evidence consolidation and
three-question verdict review are still required by the E28 scope.
No E29/E30, performance, production or model-quality claim.
