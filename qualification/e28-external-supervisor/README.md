# E28 external GPU safety supervisor

Offline policy for an outer supervisor. It is not inside a CUDA client and it
does not replace the static live hold.

`LIVE_SUPERVISION_ENABLED` is false. `run_live` returns before any host
command. Tests inject a clock, thermal and journal probes, and a worker
control. They do not call `nvidia-smi`, `journalctl`, or the GPU.

The qualified policy:

- A total budget of 60 seconds and a post-launch case budget of 5 seconds.
  Expiry asks the worker to exit, waits about one second, and kills it only
  if it is still alive. An unreaped worker requires owner recovery. A stuck
  driver can outlive the client.
- A thermal sample at least every 200 ms for the life of the worker. The
  sample must name PCI `00000000:01:00.0` and compute capability `7.5`, with
  a finite temperature at or above 0 C. A gap, a probe failure, a temperature
  at or above 75 C, or a rise of 10 C from the first sample fails the session.
- A positive current-boot kernel journal witness before the worker starts:
  one kernel record whose boot id matches the native boot id and whose cursor
  is non-empty. An empty read is a failure. Later reads fail on command
  errors, 1001 or more lines, or `Xid`, `NVRM`, `AER`, `PCIe`, `ACPI`, or
  `fallen off`.
- Cleanup errors, a non-zero live-byte count, or a bad worker status do not
  fall back to another device or to a retry.

The packed backend is not production-ready. `PRODUCTION_READY` is false.

```sh
cargo test --offline --manifest-path qualification/e28-external-supervisor/Cargo.toml
cargo fmt --check --all --manifest-path qualification/e28-external-supervisor/Cargo.toml
cargo clippy --offline --all-targets --manifest-path qualification/e28-external-supervisor/Cargo.toml -- -D warnings
```
