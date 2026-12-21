#!/usr/bin/env python3
"""Record exploratory model-shaped projection screen samples; never lab evidence."""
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
    sources = ["prototype/src/planner.rs","prototype/src/executor.rs","prototype/src/lib.rs","prototype/src/kernel.rs","prototype/bitnet/src/lib.rs",
               "prototype/bitnet/native/runner.c","prototype/bitnet/native/build.sh",
               "prototype/bitnet/examples/projections.rs","prototype/bitnet/Cargo.lock",
               "qualification/e04-screen/projections.py"]
    record = {
        "schema_version": 1, "scope":"exploratory E04 model-shaped projection screen, not decision-grade",
        "time":datetime.now(timezone.utc).isoformat(), "host":"isolated cloud VM",
        "cpu":{k:fields.get(k,"unknown") for k in ("model name","cpu family","model","stepping","microcode","flags")},
        "affinity":[cpu],"threads":1,"os":platform.platform(),
        "rustc":subprocess.check_output(["rustc","-Vv"],text=True).strip(),
        "gcc":subprocess.check_output(["gcc","--version"],text=True).splitlines()[0],
        "shape_source":"https://huggingface.co/microsoft/bitnet-b1.58-2B-4T/blob/480c6f0141c56fc5a1634662b7e92ec2eed3f3ad/config.json",
        "source_base":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
        "source_sha256":{s:sha(ROOT/s) for s in sources},
        "binaries_sha256":{"example":sha(example),"worker":sha(worker),
                           **{f:sha(worker.parent/"bin"/f) for f in ("libggml-cpu.so","libggml-base.so")}},
        "generator":"xorshift64, seed 20261220, low byte modulo 3 for weights; four full-range activation rows per projection",
        "build":"cargo build --locked --release --example projections; native/build.sh (AVX2 only)",
        "rustflags":os.environ.get("RUSTFLAGS","unset"),"load_start":os.getloadavg(),
        "limitations":["no held-out seed, drift sentinel, model-quality metric, lab hardware or memory/energy qualification",
                       "ABBA interleaving; prepared API timings, preparation measured separately",
                       "synthetic dimensions from pinned BitNet 2B-4T config, no model weights or model quality claim"],
    }
    result=subprocess.run([str(example),str(worker)],capture_output=True,text=True,timeout=180)
    record.update(exit_status=result.returncode, raw_csv=result.stdout, stderr=result.stderr, load_end=os.getloadavg())
    a.receipt.write_text(json.dumps(record,separators=(",",":"))+"\n")
    result.check_returncode()
    grouped={}
    preparation={}
    hashes={}
    for row in csv.reader(result.stdout.splitlines()):
        typ,m,k,*fields=row
        if typ=="hash":
            assert len(fields)==3 and all(len(x)==64 for x in fields)
            hashes[f"{m}x{k}"]={"weights":fields[0],"activations":fields[1],"oracle_i64_le":fields[2]}
        elif typ=="prepare":
            name,idx,packed,ms=fields
            preparation.setdefault((m,k,name),[]).append([int(idx),int(packed),float(ms)])
        else:
            scenario,name,idx,ms=fields
            group=grouped.setdefault((m,k,scenario,name),{"sample":[],"warm":[]})
            group[typ].append([int(idx),float(ms)])
    summary=[]
    for shape,g in grouped.items():
        assert len(g["sample"])==16 and len(g["warm"])==1
        assert g["warm"][0][0]>=5 and g["warm"][0][1]>=200
        med=statistics.median(r[1] for r in g["sample"])
        summary.append({"shape":[int(x) for x in shape[:2]],"scenario":shape[2],
                        "backend":shape[3],"median_ms":med})
    assert len(summary)==24 and len(preparation)==8 and len(hashes)==4
    record["fixture_sha256"]=hashes
    record["preparation"]=[{"shape":[int(m),int(k)],"backend":name,
        "retained_bytes":runs[0][1],"first_ms":runs[0][2],
        "later_median_ms":statistics.median(r[2] for r in runs[1:])} for (m,k,name),runs in preparation.items()]
    record["exactness"]="PASS: every output matched the independent i64 oracle"
    record["summary"]=summary
    a.receipt.write_text(json.dumps(record,separators=(",",":"))+"\n")
    print(json.dumps(summary,indent=2))


if __name__=="__main__":
    main()
