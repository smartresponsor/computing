#!/usr/bin/env python3
"""P11 local read-only receipt. No benchmark, remote access or writes."""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess

MODELS = {"poweredge r730", "poweredge r730xd"}
ALIASES = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
GO_REFS = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:#-]{0,127}")
MAX_READ = 1_000_000
FLAGS = ("avx", "avx2", "fma", "avx512f", "avx512bw", "avx512vl",
         "avx512dq", "avx512cd", "avx512_vbmi", "avx512_vbmi2",
         "avx512_vnni", "amx_tile", "amx_int8", "sse4_2", "popcnt",
         "bmi2", "rdtscp", "constant_tsc", "nonstop_tsc")

def read(path):
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_READ + 1)
        if len(data) > MAX_READ:
            return None
        return data.decode("utf-8", errors="replace").strip()
    except OSError:
        return None

def obs(path):
    v = read(path)
    return {"source": str(path), "value": v, "status": "OBSERVED" if v is not None else "UNAVAILABLE"}

def cmd(argv, limit=4):
    # Fixed, absolute paths only; no shell, no user-controlled arguments.
    try:
        p = subprocess.run(argv, capture_output=True, text=True,
                           timeout=limit, check=False,
                           env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
        out = p.stdout[:MAX_READ].strip()
        return {"argv": argv, "exit_code": p.returncode, "stdout": out,
                "status": "OBSERVED" if p.returncode == 0 else "UNAVAILABLE"}
    except (OSError, subprocess.TimeoutExpired):
        return {"argv": argv, "status": "UNAVAILABLE"}

def model_ok(v):
    return isinstance(v, str) and v.strip().lower() in MODELS

def common_flags(text, allowed):
    if not text or not allowed:
        return None
    by_cpu = {}
    for block in text.split("\n\n"):
        fields = {}
        for line in block.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                fields[k.strip()] = v.strip()
        try:
            by_cpu[int(fields["processor"])] = set(fields["flags"].split())
        except (KeyError, ValueError):
            continue
    if not set(allowed) <= set(by_cpu):
        return None
    return sorted(set.intersection(*(by_cpu[i] for i in allowed)))

def cpu_id_fields(text):
    if not text:
        return None
    keys = {"model name", "cpu family", "model", "stepping", "microcode"}
    return sorted(set(line.strip() for line in text.splitlines()
                      if ":" in line and line.split(":", 1)[0].strip() in keys))

def lane(flags):
    if flags is None:
        return "UNKNOWN"
    fs = set(flags)
    if not {"avx", "avx2"} <= fs:
        return "AVX2_UNSUPPORTED"
    if {"avx512f", "avx512bw"} <= fs:
        return "AVX2_AND_AVX512F_BW"
    return "AVX2_ONLY"

def selected(text, allowed):
    if text is None:
        return None
    return [line for line in text.splitlines()
            if line.split(":", 1)[0] in allowed]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host-alias", required=True)
    parser.add_argument("--owner-go-ref", required=True,
                        help="Non-secret existing owner approval reference; not itself authority.")
    args = parser.parse_args()
    if not ALIASES.fullmatch(args.host_alias) or not GO_REFS.fullmatch(args.owner_go_ref):
        parser.error("Use non-secret short alias and reference; no credentials.")
    result = dict(schema="computing.p11.host-inventory.v1",
                  collected_at=dt.datetime.now(dt.timezone.utc).isoformat(),
                  host_alias=args.host_alias, owner_go_reference=args.owner_go_ref,
                  live_authorized=False, production_ready=False)
    model = obs("/sys/class/dmi/id/product_name")
    result["dmi_model"] = model
    if os.geteuid() == 0 or not model_ok(model["value"]):
        result["status"] = "BLOCKED_HOST_IDENTITY_OR_ROOT"
        print(json.dumps(result, indent=2))
        return 2
    allowed = sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else []
    cpu = read("/proc/cpuinfo")
    flags = common_flags(cpu, allowed)
    result.update(status="CAPTURED_NOT_QUALIFIED",
                  affinity=allowed, cpu_id_fields=cpu_id_fields(cpu),
                  common_allowed_cpu_flags=flags,
                  isa_summary={f: (None if flags is None else f in flags) for f in FLAGS},
                  isa_lane=lane(flags),
                  os_release=obs("/etc/os-release"),
                  kernel=cmd(["/usr/bin/uname", "-srmo"]),
                  cpu_topology=cmd(["/usr/bin/lscpu", "--json"]),
                  cpu_nodes=cmd(["/usr/bin/lscpu", "-e=CPU,NODE,SOCKET,CORE,ONLINE"]),
                  numa=cmd(["/usr/bin/numactl", "--hardware"]),
                  virtualisation=cmd(["/usr/bin/systemd-detect-virt"]),
                  meminfo=selected(read("/proc/meminfo"), {"MemTotal", "MemAvailable", "SwapTotal", "HugePages_Total"}),
                  dimm_channel_ecc={"status": "UNAVAILABLE_REQUIRES_SEPARATE_EVIDENCE"},
                  disk_health={"status": "UNAVAILABLE_REQUIRES_SEPARATE_EVIDENCE"},
                  disks=cmd(["/usr/bin/lsblk", "-J", "-o", "TYPE,SIZE,ROTA,TRAN"]),
                  boot_options=[x for x in (read("/proc/cmdline") or "").split()
                                if x.split("=", 1)[0] in
                                {"isolcpus", "nohz_full", "mitigations", "numa", "nosmt"}],
                  thp=obs("/sys/kernel/mm/transparent_hugepage/enabled"),
                  idle_load=obs("/proc/loadavg"),
                  governor=obs("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor"),
                  turbo=obs("/sys/devices/system/cpu/intel_pstate/no_turbo"))
    st = os.statvfs(".")
    result["cwd_filesystem"] = {"available_bytes": st.f_bavail * st.f_frsize,
                                "total_bytes": st.f_blocks * st.f_frsize}
    result["thermal"] = [obs(p) for p in sorted(Path("/sys/class/thermal").glob("thermal_zone*/temp"))[:64]]
    result["rapl_energy_sources_present"] = len(list(Path("/sys/class/powercap").glob("intel-rapl:*/energy_uj")))
    result["wall_meter"] = {"status": "UNKNOWN"}
    result["toolchain"] = [cmd([f"/usr/bin/{tool}", "--version"]) for tool in
                           ("gcc", "g++", "cmake", "python3", "rustc", "cargo", "git", "ldd")]
    print(json.dumps(result, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
