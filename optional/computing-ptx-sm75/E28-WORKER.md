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
