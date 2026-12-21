#!/usr/bin/env python3
"""Record exploratory finite-session amortization samples; never lab evidence."""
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
    sources = ["prototype/src/executor.rs","prototype/src/lib.rs","prototype/src/kernel.rs","prototype/bitnet/src/lib.rs",
               "prototype/bitnet/native/runner.c","prototype/bitnet/native/build.sh",
               "prototype/bitnet/examples/session.rs","prototype/bitnet/Cargo.lock",
               "qualification/e04-screen/session.py"]
    record = {
        "schema_version": 1, "scope":"exploratory E04 finite-session transport, not decision-grade",
        "time":datetime.now(timezone.utc).isoformat(), "host":"isolated cloud VM",
        "cpu":{k:fields.get(k,"unknown") for k in ("model name","cpu family","model","stepping","microcode","flags")},
        "affinity":[cpu],"threads":1,"os":platform.platform(),
        "rustc":subprocess.check_output(["rustc","-Vv"],text=True).strip(),
        "gcc":subprocess.check_output(["gcc","--version"],text=True).splitlines()[0],
        "source_base":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
        "source_sha256":{s:sha(ROOT/s) for s in sources},
        "binaries_sha256":{"example":sha(example),"worker":sha(worker),
                           **{f:sha(worker.parent/"bin"/f) for f in ("libggml-cpu.so","libggml-base.so")}},
        "generator":"xorshift64, seed 20261220, low byte modulo 3 for weights; distinct full-range activation matrices per group",
        "build":"cargo build --locked --release --example session; native/build.sh (AVX2 only)",
        "rustflags":os.environ.get("RUSTFLAGS","unset"),"load_start":os.getloadavg(),
        "limitations":["no held-out seed, drift sentinel, model-quality metric, lab hardware or memory/energy qualification",
                       "ABC/CBA interleaving; preprepared weights; preparation cost excluded",
                       "finite independent groups only; not interactive latency, no persistent process"],
    }
    result=subprocess.run([str(example),str(worker)],capture_output=True,text=True,timeout=180)
    record.update(exit_status=result.returncode, raw_csv=result.stdout, stderr=result.stderr, load_end=os.getloadavg())
    a.receipt.write_text(json.dumps(record,separators=(",",":"))+"\n")
    result.check_returncode()
    grouped={}
    for typ,b,m,k,count,name,idx,ms in csv.reader(result.stdout.splitlines()):
        group=grouped.setdefault((b,m,k,count,name),{"sample":[],"warm":[]})
        group[typ].append([int(idx),float(ms)])
    summary=[]
    for shape,g in grouped.items():
        assert len(g["sample"])==16 and len(g["warm"])==1
        assert g["warm"][0][0]>=5 and g["warm"][0][1]>=200
        med=statistics.median(r[1] for r in g["sample"])
        summary.append({"shape":[int(x) for x in shape[:3]],"frames":int(shape[3]),
                        "mode":shape[4],"median_group_ms":med,"median_ms_per_frame":med/int(shape[3])})
    assert len(summary)==12
    record["exactness"]="PASS: every output matched the independent i64 oracle"
    record["summary"]=summary
    a.receipt.write_text(json.dumps(record,separators=(",",":"))+"\n")
    print(json.dumps(summary,indent=2))


if __name__=="__main__":
    main()
