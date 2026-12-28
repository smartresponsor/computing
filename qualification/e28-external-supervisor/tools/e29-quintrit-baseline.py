#!/usr/bin/env python3
"""Exact ternary AVX2 comparator on the original E28 fixture population."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import time

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    p.add_argument("data", type=Path)
    p.add_argument("binary", type=Path)
    p.add_argument("rust_source", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    manifest = a.manifest.read_bytes()
    cases = json.loads(manifest)["cases"]
    assert len(cases) == len({c["id"] for c in cases}) == 16
    assert sum(c["alphabet"] == "ternary" for c in cases) == 8
    env = dict(os.environ, RAYON_NUM_THREADS="1", CUDA_VISIBLE_DEVICES="")
    results = []
    for c in cases:
        if c["alphabet"] != "ternary":
            continue
        b, m, k = c["shape"]
        tag = f"s3-ternary-{m}x{k}"
        assert c["id"] == f"{tag}-b{b}"
        for suffix, key, size, prefix in (
            ("w.i8","w_sha256",m*k,m*k),
            ("packed.u8","packed_sha256",m*((k+4)//5),None),
            ("x.i8","x_sha256",4*k,b*k),
            ("y.i64le","y_sha256",4*m*8,b*m*8),
        ):
            raw = (a.data / f"{tag}.{suffix}").read_bytes()
            assert len(raw) == size and sha(raw[:prefix]) == c[key], (c["id"], suffix)
        start = time.monotonic_ns()
        out = subprocess.run([str(a.binary),str(a.data),"ternary",str(b),str(m),str(k),"5"],
                             check=True,capture_output=True,text=True,timeout=45,env=env).stdout
        samples = []
        for line in out.splitlines():
            repeat,mode,prep,elapsed,retained = line.split(",")
            samples.append(dict(repeat=int(repeat),mode=mode,host_prepare_ns=int(prep),
                                execute_ns=int(elapsed),retained_bytes=int(retained),
                                total_ns=int(elapsed)+(int(prep) if mode=="cold" else 0)))
        assert [(s["repeat"],s["mode"]) for s in samples] == [(i,mode) for i in range(5) for mode in ("cold","warm")]
        assert len({s["retained_bytes"] for s in samples}) == 1
        assert all(s["execute_ns"]>0 and s["host_prepare_ns"]>0 and s["retained_bytes"]>0 for s in samples)
        results.append(dict(id=c["id"],input=c,samples=samples,process_wall_ns=time.monotonic_ns()-start,
                            cold_median_ns=statistics.median(s["total_ns"] for s in samples if s["mode"]=="cold"),
                            warm_median_ns=statistics.median(s["total_ns"] for s in samples if s["mode"]=="warm")))
    receipt=dict(schema=1,status="E29_CPU_QUINTRIT_AVX2_PASS_NO_GPU",live_authorized=False,
                 production_ready=False,manifest_sha256=sha(manifest),binary_sha256=sha(a.binary.read_bytes()),
                 rust_source_sha256=sha(a.rust_source.read_bytes()),source_sha256=sha(Path(__file__).read_bytes()),
                 loader_commit="3086137c232594fdd7e164d9f9d15441d38cfa78",
                 quintrit_rev="7069d80c91de34178204a7baf1ee915bff62ef1c",
                 cpu_model=next(x.split(":",1)[1].strip() for x in Path("/proc/cpuinfo").read_text().splitlines() if x.startswith("model name")),
                 cpu_affinity=sorted(os.sched_getaffinity(0)),rayon_threads=1,
                 unsupported=[c["id"] for c in cases if c["alphabet"]!="ternary"],
                 timing_scope="release build; cold=logical validation and transformed weight preparation plus first exact API execute; warm=retained transformed weights API execute; excludes fixture I/O and expected vector comparison; not equivalent to packed-import cold scope",
                 cases=results)
    with a.output.open("x") as f:
        json.dump(receipt,f,sort_keys=True,indent=2)
        f.write("\n")
    print(receipt["status"],len(results),sum(len(c["samples"]) for c in results))
    for c in results:
        print(c["id"],round(c["cold_median_ns"]/1e6,3),round(c["warm_median_ns"]/1e6,3))
if __name__=="__main__":
    main()
