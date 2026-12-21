#!/usr/bin/env python3
"""Record exploratory prepared-weight amortization samples; never lab evidence."""
import argparse
import csv
import hashlib
import json
import os
import platform
import statistics
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("example", type=Path)
    p.add_argument("worker", type=Path)
    p.add_argument("receipt", type=Path)
    a = p.parse_args()
    if a.receipt.exists():
        p.error("retain earlier receipts")
    example, worker = a.example.resolve(), a.worker.resolve()
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    os.environ["RAYON_NUM_THREADS"] = "1"
    info = next(block for block in Path("/proc/cpuinfo").read_text().split("\n\n")
                if block.splitlines()[0].split(":")[-1].strip() == str(cpu))
    fields = {k.strip(): v.strip() for k,v in (line.split(":",1) for line in info.splitlines() if ":" in line)}
    sources = ["prototype/src/executor.rs","prototype/src/kernel.rs","prototype/bitnet/src/lib.rs",
               "prototype/bitnet/native/runner.c","prototype/bitnet/native/build.sh",
               "prototype/bitnet/examples/reuse.rs","prototype/bitnet/Cargo.lock",
               "qualification/e04-screen/reuse.py"]
    record = {
        "schema_version": 1, "scope":"exploratory E04 preparation reuse, not decision-grade",
        "time":datetime.now(timezone.utc).isoformat(), "host":"isolated cloud VM",
        "cpu":{k:fields.get(k,"unknown") for k in ("model name","cpu family","model","stepping","microcode","flags")},
        "affinity":[cpu],"threads":1,"os":platform.platform(),
        "rustc":subprocess.check_output(["rustc","-Vv"],text=True).strip(),
        "gcc":subprocess.check_output(["gcc","--version"],text=True).splitlines()[0],
        "source_base":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
        "source_sha256":{s:sha(ROOT/s) for s in sources},
        "binaries_sha256":{"example":sha(example),"worker":sha(worker),
                           **{f:sha(worker.parent/"bin"/f) for f in ("libggml-cpu.so","libggml-base.so")}},
        "generator":"xorshift64, seed 20261220, low byte modulo 3 for weights; four full-range activation matrices per shape",
        "build":"cargo build --locked --release --example reuse; native/build.sh (AVX2 only)",
        "rustflags":os.environ.get("RUSTFLAGS","unset"),"load_start":os.getloadavg(),
        "limitations":["no held-out seed, drift sentinel, model-quality metric, lab hardware or memory/energy qualification",
                       "separate backend runs; paired raw/reuse within each backend",
                       "retained bytes exclude metadata, scratch and peak allocation; one subprocess per BitNet execute"],
    }
    result=subprocess.run([str(example),str(worker)],capture_output=True,text=True,timeout=180)
    record.update(exit_status=result.returncode, raw_csv=result.stdout, stderr=result.stderr, load_end=os.getloadavg())
    a.receipt.write_text(json.dumps(record,separators=(",",":"))+"\n")
    result.check_returncode()
    grouped={}
    for typ,b,m,k,name,block,idx,ms in csv.reader(result.stdout.splitlines()):
        group=grouped.setdefault((b,m,k,name),{"prep":[],"raw":[],"reuse":[],"packed":[]})
        group[typ].append(float(ms))
        if typ=="prep": group["packed"].append(int(idx))
    summary=[]
    for shape,g in grouped.items():
        assert len(g["prep"])==4 and len(g["raw"])==len(g["reuse"])==64
        assert len(set(g["packed"]))==1
        med={k:statistics.median(g[k]) for k in ("prep","raw","reuse")}
        summary.append({"shape":[int(x) for x in shape[:3]],"backend":shape[3],"retained_bytes":g["packed"][0],
                        "median_ms":med,"amortized_reuse_ms_16":med["reuse"]+med["prep"]/16})
    assert len(summary)==6
    record["exactness"]="PASS: every output matched the independent i64 oracle"
    record["summary"]=summary
    a.receipt.write_text(json.dumps(record,separators=(",",":"))+"\n")
    print(json.dumps(summary,indent=2))


if __name__=="__main__":
    main()
