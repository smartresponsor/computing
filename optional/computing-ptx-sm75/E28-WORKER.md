# E28 fixed-fixture CUDA worker (live hold)

This binary is built only in the optional CUDA crate, not the CPU oracle.
It is statically refused before input or CUDA initialization while both
`LIVE_QUALIFICATION_ENABLED` and `PRODUCTION_READY` remain false.
No environment variable or CLI argument releases this hold.

The future managed worker interface accepts exactly one JOB with a
bounded session token, one of two owner-defined fixture IDs, exact PCI
`00000000:01:00.0`, SHA-256 of the canonical little-endian i64 output,
and a launch count of one. The worker emits READY only after validating
the binding, and never opens CUDA until the exact GO frame. It requires
agreement of the scalar oracle, fixed expected output and actual packed
GPU vector; no CPU fallback. Explicit release and context close must
succeed, launch count must equal one and live bytes must be zero before
the RESULT PASS frame. Parent-side EOF, manager exit and containment are
separate requirements.

| Fixture | Exact expected i64 output |
| --- | --- |
| e28-ternary-first | [157, 40] |
| e28-pentary-extreme | [506] |

The worker-specific loader checks the selected ordinal's PCI string via
the documented [CUDA Driver API cuDeviceGetPCIBusId](https://docs.nvidia.com/cuda/cuda-driver-api/cuda_driver_api/group__CUDA__MEM.html)
before context creation. Device mismatch, unavailable identity or driver
error refuse execution. No alternate ordinal is searched.

Offline tests exercise the worker protocol with injected synthetic
results, the independent scalar oracle, and mocked PCI ABI. The actual
binary is statically disabled, and cannot be passed into the current
synthetic-only managed relay. A separate owner-approved live candidate
must establish an exact executable hash, real manager admission, GPU
preflight, telemetry continuity/cadence and a bounded run window; no
live qualification or production claim is made here.

The terminal result now includes a separate canonical `VALUES <i64> ...\n` line containing the actual output vector, emitted only after numerical equality and cleanup checks. The expected job digest is not itself result evidence. Managed numerical consumers must validate the exact values and expected little-endian digest independently, reject missing/extra/malformed output, and require EOF plus exact native manager termination/containment. The live holds are unchanged.

## Isolated owner Stage 1 candidate (feature off by default)

`e28-owner-stage1` is an experiment-only, separately built worker variant.
The default executable and standard loader entry points remain held; no
production status changes. The candidate requires the exact command
argument `--e28-stage1-owner-candidate`, exact session binding
`e28-gold-stage1-20261227`, one of the two original fixtures, fixed PCI,
exact expected digest, and supervisor GO before calling the separate
Gold-only CUDA entry. This is a trusted owner experiment, not a security
boundary against the owner running their own binary. Only the separately
pinned build, after a fresh preflight and run-specific owner approval, may
be admitted by the independent managed relay. Feature tests use mocks;
no live GPU launch in a build qualification.

## Guarded output candidate (offline validation required)

For each nonempty GPU result, reserve and charge 32-byte prefix and suffix guards in the same Y allocation. The kernel receives only the checked aligned interior address. Initialize both guards to distinct fixed bytes and the interior to a non-result pattern; copy the complete allocation back and validate both guards before returning any i64 values. Corruption poisons the context and returns BackendFault (never CPU fallback). Explicit free uses the original base. The loader exposes a count of guarded readbacks after successful X/Y cleanup; a future separately pinned worker must bind that witness to its result. Existing Stage 1 wire/session and historical tested ELF remain unchanged; a new candidate is not live-authorized.

### Guarded Stage 1 inline candidate (held)

The new binary is distinct from the historical two-case Stage 1 binary. It admits
only the thirteen inline cases from the independently CPU-qualified
`e28-matrix-v1.json` (manifest SHA256
`c206639742e9312dc8063e70b2d12d680a35f98723caa17acb3a86104461ab08`).
The two empty-output no-launch cases and eight full-output cases are not admitted
by this worker. Before CUDA, fixed logical input and packed/expected output digests
must match. The separately built owner candidate requires the exact
`--e28-stage1-inline-guarded-candidate` argument, session
`e28-gold-stage1-inline-guarded-v1`, fixed Gold PCI and exact GO.
A success frame includes a separate `GUARDS 1` witness after `VALUES`.
No successful frame without precisely one guard check, one launch, exact values,
zero live bytes and successful release/close. A matching independently qualified
supervisor parser, immutable executable binding, and fresh owner live window are
required before any GPU run. The default and production gates remain false.

### Stage 1 full-output held candidate
The eight exhaustive Stage 1 compute fixtures above the inline output limit
are admitted exclusively under `e28-gold-stage1-full-guarded-v1` and explicit
`--e28-stage1-full-guarded-candidate`. The existing inline session cannot
select a full fixture and vice versa. Input remains bounded to 512 bytes.
The result carries `DATA i64le <count> <lowercase hex>` with every actual
signed i64 byte, 17..1280 values (136..10240 bytes, 272..20480 hex chars),
followed by the canonical guard witness. Exact CPU oracle, digest, single
launch, one guard check, zero live bytes and close remain mandatory.
The outer separate full-output relay/supervisor must compare and retain
all actual bytes, bound transport, prove EOF, containment and zero exit.
Offline only: no full-output GPU authorization, production enablement,
or historical inline binary replacement follows.
