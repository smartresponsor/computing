# E28 corrected Python candidate — offline qualification only / HOLD

The [historical archive](../e28-experimental/RECEIPT.md) is inert evidence,
**DO NOT RUN its .py.txt files**. This candidate is separate: it neither imports
nor executes historical Python code. It reads the original packed/unpacked
PTX as non-executable data, checks each SHA-256 pin and only passes verified
bytes to a Driver API instance in an explicitly requested, fresh worker process.

## What is corrected

The CUDA JIT log-buffer capacity options 4 and 6 contain immediate numeric
byte counts (16384), not addresses of u32 capacity variables. The actual
buffers and image stay alive through the call. The mocked ABI test checks both
numeric slots and the allocated last bytes. No raw log text, addresses, tokens
or credentials are exported.

The candidate validates lengths, i8 inputs, ternary/pentary weights, PTX u32
index arithmetic, aggregate device allocation (64 MiB) and exact signed i64
outputs. A fresh child owns a context only after successful creation, checks
the current context on cleanup, binds functions before creating a context,
and attempts explicit frees/unloads and context destruction. Failed or
ambiguous frees are not retried; cleanup errors, uncertain execution and any
numerical mismatch fail the run. There is no GPU-to-CPU fallback or automatic
retry. Device selection is pinned by PCI bus ID and compute capability 7.5.

CPU and mocked tests can be run with the standard library only:

```sh
cd qualification/e28-requalification-candidate
python3 -B run.py --cpu-only
python3 -B test_candidate.py
```

The 25 deterministic packed receipt fixtures are reproduced from a new local
CPU oracle and canonical packing logic; exact input, output and packed hashes
match the historical sanitized manifest. Mocked GPU tests simulate 46 launches
and faults on Driver API operations. **These are mocks, not GPU or ABI
compatibility qualification against the actual installed driver.**

## Future live run boundary (not authorized by this change)

Invoking without `--gpu`, exact `--owner-go E28_GPU_REQUALIFICATION_APPROVED`,
`--pci`, `--case` and `--output-root` does not query a GPU or load CUDA. The
source constant LIVE_QUALIFICATION_ENABLED is also False: even a complete
opt-in CLI invocation and direct supervisor/worker entry remain blocked.
A separate reviewed owner-authorized change must enable it. The
acknowledgment string is an explicit local guard, not authentication or a
replacement for a separately recorded owner decision. Do not invoke live mode
until independent review, host authorization and external supervisor validation.

The future live mode intentionally bounds one selected fixture (one unpacked
and one packed comparison, or zero launches for empty output) per invocation.
It does not repeat the full historical session or claim device prepared-weight
reuse for the fixtures named reuse_first/reuse_second. Every live invocation
requires a new owner decision; no automation or bulk replay is provided. A
successful candidate result is named CANDIDATE_NUMERICAL_PASS_NOT_QUALIFIED,
not E28 complete or production-ready.

- Requires Linux, an existing trusted CUDA Driver API library and existing
  nvidia-smi/journalctl; no new install. Environment overrides for loader or
  CUDA device selection are denied. Future host qualification must verify
  native library provenance and actual Driver API ABI/feature compatibility.
- The owner supplies an existing owner-private directory outside the repo and
  archival/scratch paths. Each run creates a new 0700 directory and exclusive
  0600 receipt; historical files are never overwritten.
- Supervisor checks device identity, finite temperature (<75 C and less than
  10 C above initial reading) and kernel journal before starting a worker (including an actual current-boot
  kernel journal record and a matching native boot ID as a positive access witness),
  before granting launch, periodically between messages and after clean exit.
  Telemetry command failure, stderr, timeout, missing positive log-access witness, journal truncation, flagged
  events or ambiguous identity denies the run. This is sampled telemetry, not
  continuous thermal/throttle/power coverage or proof all host issues are
  observable. Journal permissions and SSH stability must be separately proven.
- The supervisor uses a separate worker-process deadline of 60 seconds total
  (including preflight/JIT/cleanup) and 5 seconds for one fixture pair after
  launch permission, with bounded telemetry subprocess timeouts. Deadline
  expiry invalidates the run and attempts terminate/reap then kill/reap with
  up to two additional seconds of cleanup grace. A GPU driver or OS hang may
  survive its client; this is not a hard GPU kernel cancellation guarantee.
  Worker-reap failure or any failed/uncertain GPU process requires explicit
  owner recovery and independent device/driver health verification before
  another run. Use an independently qualified outer host process supervisor
  for any actual GPU qualification; do not rely on Python alone.

No GPU operation, driver query, E29 benchmark, E30 selector, production runtime,
or toolchain install was performed to qualify this source. E28 remains
in_progress, bounded E28 experiment only (OD-2026-12-26-E28); live run still requires an owner-named window. The optional Rust loader is outside this candidate.
