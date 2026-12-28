#!/usr/bin/env python3
"""Run pinned CPU-only benchmarks, verifying complete E28 fixtures and results."""
import argparse
import hashlib
import json
import os
import pathlib
import statistics
import subprocess
import time

def sha(data):
    return hashlib.sha256(data).hexdigest()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=pathlib.Path)
    p.add_argument("data", type=pathlib.Path)
    p.add_argument("binary", type=pathlib.Path)
    p.add_argument("output", type=pathlib.Path)
    a = p.parse_args()
    manifest = a.manifest.read_bytes()
    cases = json.loads(manifest)["cases"]
    assert len(cases) == len({c["id"] for c in cases}) == 16
    results = []
    for c in cases:
        b, m, k = c["shape"]
        kind = c["alphabet"]
        tag = f"s3-{kind}-{m}x{k}"
        assert c["id"] == f"{tag}-b{b}"
        for suffix, key, length, prefix in (
            ("w.i8", "w_sha256", m*k, m*k),
            ("packed.u8", "packed_sha256", m*((k+(4 if kind=="ternary" else 2))//(5 if kind=="ternary" else 3)), None),
            ("x.i8", "x_sha256", 4*k, b*k),
            ("y.i64le", "y_sha256", 4*m*8, b*m*8),
        ):
            raw = (a.data / f"{tag}.{suffix}").read_bytes()
            assert len(raw) == length and sha(raw[:prefix]) == c[key], (c["id"], suffix)
        start = time.monotonic_ns()
        output = subprocess.run([str(a.binary), str(a.data), kind, str(b),str(m),str(k),"3"],
                                check=True, capture_output=True, text=True, timeout=45).stdout
        samples = []
        for line in output.splitlines():
            repeat, mode, prep, elapsed = line.split(",")
            samples.append(dict(repeat=int(repeat), mode=mode, host_prepare_ns=int(prep), execute_ns=int(elapsed),
                                total_ns=int(elapsed)+(int(prep) if mode=="cold" else 0)))
        assert [(s["repeat"], s["mode"]) for s in samples] == [(i, mode) for i in range(3) for mode in ("cold","warm")]
        assert all(s["execute_ns"]>0 and s["host_prepare_ns"]>0 for s in samples)
        results.append(dict(id=c["id"], input=c, samples=samples, process_wall_ns=time.monotonic_ns()-start,
                            cold_median_ns=statistics.median(s["total_ns"] for s in samples if s["mode"]=="cold"),
                            warm_median_ns=statistics.median(s["total_ns"] for s in samples if s["mode"]=="warm")))
    receipt=dict(schema=1,status="E29_CPU_PACKED_ORACLE_BASELINE_PASS_NO_GPU",live_authorized=False,
                 production_ready=False,manifest_sha256=sha(manifest),binary_sha256=sha(a.binary.read_bytes()),
                 source_sha256=sha(pathlib.Path(__file__).read_bytes()),loader_commit="3086137c232594fdd7e164d9f9d15441d38cfa78",
                 cpu_model=next(x.split(":",1)[1].strip() for x in pathlib.Path("/proc/cpuinfo").read_text().splitlines() if x.startswith("model name")),
                 cpu_affinity=sorted(os.sched_getaffinity(0)),timing_scope="release build; cold=packed validation+copy+hash then CPU execute; warm=reuse host packed weights, including decode; excludes fixture I/O and result comparison; process wall includes both",
                 cases=results)
    with a.output.open("x") as f:
        json.dump(receipt,f,sort_keys=True,indent=2)
        f.write("\n")
    print(receipt["status"],len(results),sum(len(x["samples"]) for x in results))
    for c in results:
        print(c["id"],round(c["cold_median_ns"]/1e6,3),round(c["warm_median_ns"]/1e6,3))

if __name__=="__main__":
    main()
