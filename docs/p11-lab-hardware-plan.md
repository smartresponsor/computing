# P11 Lab and host plan (hardware qualification procedure)

Local GPU research candidate added: owner-reported working HP GTX 1650 Mobile (4 GiB). See [M3.G local GPU qualification](gpu-qualification.md) for evidence limits and safety gates. R730xd remains the CPU lab target; distributed cluster and VM excluded from this milestone.

Status: drafted 2026-12-20 (America/Chicago). Planning only. This
document authorizes no host access, no measurement run, and no code,
and it does not confirm the P07 preliminary recommendation; the owner
decision on P07 remains for later. Until the procedure below has been
executed under a separate owner GO naming the host and scope, lab
performance claims remain **BLOCKED** (P01 claim C06), and every host
fact in this document is labelled *claimed*, not *verified*.

Inputs: P01 claim register (C06), P09 benchmark protocol (evidence
schema, first-application prerequisites), P10 verification plan
(verdict vocabulary), E02/E03 receipts (ISA paths that matter).

## Claimed versus verified

The backlog and `qualification.md` name two candidate hosts:

| Host (claimed) | CPU (claimed) | ISA (claimed) | Status |
|---|---|---|---|
| Dell R740xd | dual Xeon Gold 6130 | AVX2, AVX512F/BW; no VNNI, no VBMI, no AMX | unverified |
| Dell R730xd | dual Xeon E5-2680 v4 | AVX2; no AVX512 | unverified |

"Claimed" means: named in project documents, with no CPUID output,
topology dump, or configuration evidence in the repository. The
external review of 2026-12-20 additionally reported that the Gold
host has no Rust toolchain; that too is a report, not a verified
fact, until the inventory below records it.

Rules that keep the distinction honest:

- A host fact is *verified* only when a dated receipt (format below)
  records the command output it came from, on that host, under an
  owner GO. Datasheet knowledge about a CPU model verifies nothing
  about a specific machine: sockets may be unpopulated, cores
  disabled in firmware, memory channels empty, AVX512 offset or
  turbo policy set by BIOS, hypervisor masking flags.
- No VNNI/VBMI/AMX assumption in either direction: presence and
  absence are both read from CPUID flags on the host, never inferred
  from the model name. This is the P11 acceptance criterion.
- AVX2 versus AVX512F/BW is decided per host from flags:
  `avx2` present and `avx512f`+`avx512bw` absent means the AVX2
  lane only; all three present means both lanes may be measured
  under P09, with frequency behaviour recorded, because AVX512
  licensing/downclocking on Gold-class parts is part of the result.
- Anything not collected is recorded as `unavailable` or `unknown`
  in the receipt, never filled from the claimed column. Unknown
  does not equal PASS (P10), and a partially verified host unblocks
  only the claims its evidence covers.

## What must be confirmed per host

1. **Identity**: hostname (or owner-chosen alias), chassis model as
   reported by the OS/firmware, date/time and timezone of collection,
   who collected it and under which owner GO.
2. **CPU**: model name, family/model/stepping, microcode revision,
   sockets populated, physical cores per socket, threads per core,
   logical CPUs online, base and measured frequency range.
3. **CPUID flags**, at minimum: `avx`, `avx2`, `fma`, `avx512f`,
   `avx512bw`, `avx512vl`, `avx512dq`, `avx512cd`, `avx512_vbmi`,
   `avx512_vbmi2`, `avx512_vnni`, `amx_tile`/`amx_int8`, plus
   `sse4_2`, `popcnt`, `bmi2`, `rdtscp`, `constant_tsc`,
   `nonstop_tsc`. Raw flag lines are kept, not just a summary.
4. **Topology/NUMA**: NUMA nodes, CPU-to-node mapping, memory per
   node, distance matrix if available, SMT state, whether the host
   is bare metal or a VM (and if a VM, which flags the hypervisor
   exposes — a VM receipt verifies the VM, not the host).
5. **Memory**: total RAM, DIMM count, size, type, rated and
   configured speed, populated channels per socket, ECC state.
   Channel population decides achievable bandwidth; a half-populated
   host is a different benchmark target and must be labelled so.
6. **OS/kernel**: distribution and version, kernel version, boot
   parameters relevant to mitigation/affinity (`isolcpus`,
   `nohz_full`, `mitigations=`), transparent hugepages setting.
7. **Frequency/thermal policy**: scaling governor, turbo enabled or
   not, AVX512 frequency offset if exposed, power cap (RAPL/package
   limits) if readable, idle and under-load temperature source
   (sensors/IPMI) availability. P09 requires governor, turbo state,
   measured frequency, temperature, and throttling flags in every
   run receipt; this plan confirms those are readable *before* a
   decision run depends on them.
8. **Toolchain**: presence and versions of `rustc`/`cargo`, `gcc`,
   `g++`, `cmake`, `python3`, `git`; C library version. Per the
   external review the Gold host reportedly has no Rust toolchain;
   the inventory confirms or refutes that per host.
9. **Isolation**: what else runs on the host, whether an idle window
   for decision runs (P09: host otherwise idle) is achievable, and
   who else can change firmware/OS state between inventory and runs.

## Collection commands (later, under separate owner GO)

Read-only inventory. Nothing here installs, writes outside a
receipt file, or changes host state. Run as an unprivileged user;
commands needing root are marked and are optional — record
`unavailable` instead of escalating silently.

```sh
date -Is; hostname; uname -a
cat /etc/os-release
lscpu                      # model, sockets, cores, threads, flags, NUMA
lscpu -e                   # per-CPU topology and online state
grep -m1 flags /proc/cpuinfo | tr ' ' '\n' | sort
grep -E 'model name|cpu family|model|stepping|microcode' /proc/cpuinfo | sort -u
numactl --hardware         # if installed; else: ls /sys/devices/system/node
free -h; grep -E 'MemTotal|HugePages' /proc/meminfo
cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null
cat /sys/devices/system/cpu/intel_pstate/no_turbo 2>/dev/null
cat /proc/cmdline
rustc --version 2>/dev/null; cargo --version 2>/dev/null
gcc --version | head -1; cmake --version | head -1; python3 --version
```

Root-only, optional, owner-approved: `dmidecode -t memory` (DIMM
slots, configured speed, channels), `dmidecode -t system` (chassis),
`sensors` / IPMI temperature and power readings, RAPL limits under
`/sys/class/powercap/`. If root is not granted, DIMM/channel detail
is recorded as `unavailable` and bandwidth claims stay qualified.

Access safety: credentials never travel through chat. The owner
either runs the commands and returns the output, or grants access
through a channel he controls (existing SSH keys, VPN, jump host)
with the scope named in the GO. No passwords, tokens, or private
keys are pasted into the conversation or committed to this
repository; receipts contain hardware facts, not access material,
and hostnames/IPs may be replaced by owner-chosen aliases.

## Receipt format

One receipt per host per collection, committed as
`docs/lab/<host-alias>-inventory-<YYYY-MM-DD>.md` (path created by
the collection PR, not by this plan), containing:

- header: host alias, claimed identity, collection date/timezone,
  collector, owner GO reference, bare-metal or VM;
- the raw command outputs (trimmed only for repetition, e.g. one
  `/proc/cpuinfo` processor block plus the sorted-unique flag list),
  each labelled with the exact command;
- a summary table mapping each required fact above to
  verified value / `unavailable` / `unknown`;
- the ISA verdict in P09 terms: which lanes this host may run
  (AVX2 only, or AVX2 + AVX512F/BW), and explicit VNNI/VBMI/AMX
  presence or absence from flags;
- toolchain verdict and the chosen delivery route (below);
- changes since the previous receipt, if any. A receipt older than
  a firmware/OS/memory change no longer verifies the host; recollect
  before decision runs if anything material changed.

## Rust toolchain versus prebuilt binary

Quintrit requires Rust ≥ 1.98 (edition 2024, E02); BitNet needs a
C toolchain. Two routes, owner's choice per host:

1. **Install a pinned toolchain on the host.** Exact `rustc`
   version recorded in the receipt; builds happen on the measured
   machine, so `-C target-cpu` and flags are auditable in place.
   Cost: changes host state, needs network or an offline installer,
   and the installed version becomes part of the evidence.
2. **Prebuilt binary with provenance.** Build elsewhere for the
   exact target, record source pins (upstream commit, harness
   commit), compiler version, full flags, and the binary's SHA-256
   in the receipt; verify the hash on the host before running.
   A binary built for a wider ISA than the host has is a protocol
   violation, not a shortcut: `target-cpu` must match the verified
   flags of that host, and the exactness gate (P09/P10) runs on the
   host before any timing.

Either route is acceptable under P09; mixing routes between
candidates in one comparison is not, unless the receipt labels each
candidate's route and the comparison is downgraded to screening.

## What unblocks lab claims

Lab claims for a host stop being BLOCKED when all of these hold:

1. an owner GO naming the host and the run scope (P09 prerequisite);
2. a committed inventory receipt verifying CPUID flags, topology,
   memory population, OS/kernel, frequency/thermal readability,
   and toolchain route for that host;
3. the P09 protocol applied as registered (shapes, seeds, exactness
   gate vs the E01 oracle before timing, phase-separated accounting,
   interleaving, drift sentinel), with P10 verdicts recorded.

Unblocking is per host and per claim: a verified Gold 6130 receipt
unblocks Gold AVX2/AVX512F/BW statements, not E5-2680 v4
statements; a VM receipt unblocks nothing about the physical host.
Until then, VM numbers (E02/E03) remain ranking evidence only, and
the P07 recommendation remains unconfirmed by lab data.

## Owner inputs still needed

- Decision on the P07 recommendation (later, per owner).
- Which host first, and access route: owner-collected output or
  granted access, with scope.
- Toolchain route per host: install pinned Rust, or prebuilt with
  provenance.
- Whether root-level inventory (DIMM/channel detail, sensors, RAPL)
  is granted or recorded as unavailable.
- Idle-window expectations for decision runs.
