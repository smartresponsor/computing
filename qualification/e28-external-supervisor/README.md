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
