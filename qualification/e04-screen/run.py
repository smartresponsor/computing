#!/usr/bin/env python3
"""Bounded exploratory screening, not P09 decision-grade lab evidence."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import statistics
import subprocess
import tempfile
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[2]
SHAPES = [
    ("S8-start", 1, 1024, 1024),
    ("proxy-B4", 4, 1024, 1024),
    ("proxy-B16-tiled", 16, 1024, 2048),
    ("S8-middle", 1, 1024, 1024),
    ("proxy-B64", 64, 1024, 1024),
    ("S8-end", 1, 1024, 1024),
]
SEED = 20261220


def command(*args):
    return subprocess.check_output(args, text=True, cwd=ROOT).strip()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stats(values):
    ordered = sorted(values)
    return {"median": statistics.median(values),
            "p95_nearest_rank": ordered[(95 * len(values) + 99)//100 - 1],
            "iqr": statistics.quantiles(values, n=4, method="inclusive")[2]
                   - statistics.quantiles(values, n=4, method="inclusive")[0]}


def parse(stdout):
    totals, phases, warm = {}, {}, {}
    for line in stdout.splitlines():
        kind, name, *fields = line.split()
        if kind == "warm":
            warm[name] = [int(fields[0]), float(fields[1])]
        elif kind == "total":
            totals.setdefault(name, []).append([int(fields[0]), float(fields[1])])
        elif kind == "phase":
            phases.setdefault(name, []).append([int(fields[0]), *map(float, fields[1:])])
        else:
            raise ValueError(line)
    if set(totals) != {"oracle", "quintrit", "bitnet"} or set(phases) != {"quintrit", "bitnet"}:
        raise ValueError("missing backend")
    if any(len(v) != 32 for v in totals.values()) or any(len(v) != 16 for v in phases.values()):
        raise ValueError("missing sample")
    if set(warm) != set(totals) or any(n < 5 or ms < 200 for n, ms in warm.values()):
        raise ValueError("warmup")
    return {"warmup_calls_ms": warm, "raw_total_ms": totals,
            "raw_phase_ms_pack_prepare_kernel_epilogue": phases,
            "total_statistics_ms": {n: stats([r[1] for r in v]) for n, v in totals.items()},
            "phase_statistics_ms": {n: [stats([r[i] for r in v]) for i in range(1, 5)]
                                    for n, v in phases.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("harness", type=Path)
    parser.add_argument("worker", type=Path)
    parser.add_argument("receipt", type=Path)
    a = parser.parse_args()
    if a.receipt.exists():
        parser.error("receipt already exists; retain earlier runs")
    harness, worker = a.harness.resolve(), a.worker.resolve()
    # Restrict this process and all children to one permitted logical CPU.
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    os.environ["RAYON_NUM_THREADS"] = "1"
    cpu_info = Path("/proc/cpuinfo").read_text().split("\n\n")
    selected = next(block for block in cpu_info
                    if block.splitlines()[0].split(":")[-1].strip() == str(cpu))
    details = dict(line.split(":", 1) for line in selected.splitlines() if ":" in line)
    details = {k.strip(): v.strip() for k, v in details.items()}
    record = {
        "schema_version": 1, "package_id": "E04-prototype-screen",
        "decision_eligible": False, "host": "isolated cloud VM, not Xeon lab",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "cpu": {k: details.get(k, "unknown") for k in
                ("model name", "cpu family", "model", "stepping", "microcode", "flags")},
        "affinity": sorted(os.sched_getaffinity(0)), "threads": 1,
        "os": platform.platform(), "python": platform.python_version(),
        "rustc": command("rustc", "-Vv"), "gcc": command("gcc", "--version").splitlines()[0],
        "source_base": command("git", "rev-parse", "HEAD"),
        "protocol_blob": command("git", "rev-parse", "HEAD:docs/p09-benchmark-protocol.md"),
        "source_hashes": {str(p.relative_to(ROOT)): digest(p) for p in [
            Path(__file__).resolve(), ROOT/"prototype/bitnet/examples/screen.rs",
            ROOT/"prototype/src/kernel.rs", ROOT/"prototype/src/executor.rs",
            ROOT/"prototype/bitnet/native/runner.c", ROOT/"prototype/bitnet/native/build.sh",
            ROOT/"prototype/bitnet/Cargo.lock"]},
        "binary_hashes": {"harness": digest(harness), "worker": digest(worker),
                          **{p.name: digest(p) for p in
                             [worker.parent/"bin/libggml-cpu.so", worker.parent/"bin/libggml-base.so"]}},
        "upstream": {"quintrit": "7069d80c91de34178204a7baf1ee915bff62ef1c",
                     "bitnet": "0b341e582afbf9e1011f24744b554c96a3477eb5",
                     "ggml": "390c307752ab78fd8189f359d6954c9ba1be74af"},
        "build": "cargo build --locked --release --example screen; native/build.sh (AVX2 only)",
        "rustflags": os.environ.get("RUSTFLAGS", "unset"),
        "generator": "Python random.Random MT19937; randbytes X, randrange(3)-1 W",
        "seed": SEED, "load_start": os.getloadavg(),
        "unavailable": ["cold fresh process comparison", "allocation/total memory",
                        "frequency", "temperature", "energy", "NUMA/memory channels",
                        "held-out seed", "hardware counters"],
        "primary_incompatible": {f"S{i}": "M*K exceeds prototype 4194304 element limit" for i in range(1, 8)},
        "secondary": "not measured; exploratory proxy shapes only",
        "runs": [],
    }
    def save():
        a.receipt.write_text(json.dumps(record, separators=(",", ":")) + "\n")
    save()
    with tempfile.TemporaryDirectory(prefix="computing-screen-") as d:
        inp, out = Path(d)/"input", Path(d)/"output"
        for name, b, m, k in SHAPES:
            rng = random.Random(SEED)
            x = rng.randbytes(b*k)
            w = bytes((rng.randrange(3) - 1) % 256 for _ in range(m*k))
            inp.write_bytes(x+w)
            run = {"workload": name, "shape": [b,m,k], "seed": SEED,
                   "weight_zero_rate": w.count(0)/len(w), "activation_zero_rate": x.count(0)/len(x),
                   "input_sha256": digest(inp), "status": "started"}
            record["runs"].append(run)
            save()
            result = subprocess.run([str(harness), str(worker), str(b), str(m), str(k),
                                     str(inp), str(out)], capture_output=True, text=True, timeout=120)
            run["exit_status"] = result.returncode
            if result.returncode:
                run.update(status="failed", stdout=result.stdout, stderr=result.stderr)
                save()
                raise RuntimeError(f"{name}: {result.stderr}")
            try:
                run.update(parse(result.stdout), status="exact", output_sha256=digest(out))
            except Exception:
                run.update(status="invalid", stdout=result.stdout, stderr=result.stderr)
                save()
                raise
            save()
    record["load_end"] = os.getloadavg()
    sentinels = [r for r in record["runs"] if r["workload"].startswith("S8")]
    record["sentinel_drift_fraction"] = {
        n: max(abs(r["total_statistics_ms"][n]["median"]/sentinels[0]["total_statistics_ms"][n]["median"]-1)
               for r in sentinels) for n in ("oracle", "quintrit", "bitnet")}
    save()


if __name__ == "__main__":
    main()
