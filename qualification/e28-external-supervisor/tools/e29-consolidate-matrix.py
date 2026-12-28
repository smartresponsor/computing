"""Independent revalidation of 48 actual paired client receipts; no device access."""
import gzip
import hashlib
import json
from pathlib import Path
import runpy
import statistics
import sys

def sha(raw):return hashlib.sha256(raw).hexdigest()
def stats(values):
    return dict(min_ns=min(values),median_ns=statistics.median(values),max_ns=max(values),samples=values)
def main():
    directory,data,fixtures=map(Path,sys.argv[1:])
    manifest=json.loads((fixtures/"e28-stage3-v1.json").read_bytes());reg={c["id"]:c for c in manifest["cases"]}
    batch=(directory/"batch-cases.json").read_bytes()
    assert sha(batch)=="6358383c10ffa6495dd7c2d43b754a7706cef907bddd289d6c17fe7b815eb428"
    client=runpy.run_path(str(directory/"run-e29-batch-case.py"))
    W=client["W"]
    expected=set((k,r) for k in reg for r in (1,2,3))
    seen=set();nonces=set();raws=[];entries=[];groups={k:[] for k in reg}
    for campaign,scope,rows in (
        ("80879f3de6564b5695e5531686f0aee6","e29-pair-pilot",json.loads((directory/"cases.json").read_bytes())),
        ("432a2c7bc28541edbfec1f16cd72b729","e29-pair-batch",json.loads(batch)),
    ):
        folder=directory/("receipts-"+campaign)
        assert len(list(folder.glob("*.json")))==len(list(folder.glob("*.attempt")))==len(rows)
        m=dict(version=2,scope=scope,campaign=campaign,worker_sha256=W["WORKER_SHA"],supervisor_sha256=client["R"]["SUPERVISOR_SHA"],cases=rows)
        for i,row in enumerate(rows):
            raw=(folder/f"{i}.json").read_bytes();v=json.loads(raw);attempt=json.loads((folder/f"{i}.attempt").read_bytes())
            key=(row["fixture"],row["repeat"]);case=reg[key[0]]
            q=dict(op="worker-bind",campaign=campaign,fixture=key[0],repeat=key[1],nonce=v["nonce"])
            assert attempt==q and key in expected and key not in seen and v["nonce"] not in nonces
            job,e,_=W["bind"](q,m,reg);client["validate_result"](v,row,e,job,v["nonce"])
            assert v["coordinator_cleanup"] in ("removed","empty")
            outputs=[bytes.fromhex(x) for x in v["output_i64le"]]
            tag=key[0].rsplit("-b",1)[0];reference=(data/(tag+".y.i64le")).read_bytes()[:8*case["output_elements"]]
            assert outputs==[reference,reference]
            assert sha(reference)==case["y_sha256"]
            seen.add(key);nonces.add(v["nonce"]);raws.append(raw)
            entries.append(dict(campaign=campaign,index=i,fixture=key[0],repeat=key[1],client_sha256=sha(raw),outputs_bytes=sum(map(len,outputs)),sensor_samples=v["samples"],sensor_sha256=v["sensor_sha256"],timing_sha256=v["pair_timing_sha256"],wire_sha256=v["pair_wire_sha256"],native_numeric_sha256=v["numeric_receipt_sha256"],supervisor_log_sha256=v["supervisor_log_sha256"]))
            groups[key[0]].append(v["pair"])
    assert seen==expected and len(raws)==48
    # Preserve the canonical original bytes for every receipt in order, not reserialized approximations.
    assert all(r.endswith(b"\n") and r.count(b"\n")==1 for r in raws)
    joined=b"".join(raws)
    archive=fixtures/"e29-matrix-client-receipts.jsonl.gz"
    with archive.open("wb") as f:
        with gzip.GzipFile(filename="",mode="wb",fileobj=f,mtime=0,compresslevel=9) as g:g.write(joined)
    assert gzip.decompress(archive.read_bytes())==joined
    cpu={v["id"]:v for v in json.loads((fixtures/"e29-cpu-packed-oracle-receipt.json").read_bytes())["cases"]}
    quin={v["id"]:v for v in json.loads((fixtures/"e29-cpu-quintrit-receipt.json").read_bytes())["cases"]}
    results=[]
    for k,pairs in groups.items():
        assert len(pairs)==3
        case=reg[k];phase={}
        for mode,index in [("cold",0),("warm",1)]:
            phase[mode]={name:stats([p["steps"][index][name] for p in pairs]) for name in ("api_wall_ns","alloc_ns","h2d_ns","launch_sync_ns","d2h_ns","free_ns")}
        timing={name:stats([p[name] for p in pairs]) for name in ("host_prepare_ns","context_init_ns","release_weights_ns","close_ns","pair_wall_ns")}
        timing["cold_to_first_result_ns"]=stats([p["host_prepare_ns"]+p["context_init_ns"]+p["steps"][0]["api_wall_ns"] for p in pairs])
        reference=cpu[k];optimized=quin.get(k)
        result=dict(id=k,shape=case["shape"],alphabet=case["alphabet"],n=3,phase=phase,timing=timing,
                    cold_h2d_bytes=pairs[0]["steps"][0]["h2d_bytes"],warm_h2d_bytes=pairs[0]["steps"][1]["h2d_bytes"],d2h_bytes=pairs[0]["steps"][0]["d2h_bytes"],
                    cpu_packed_cold_median_ns=reference["cold_median_ns"],cpu_packed_warm_median_ns=reference["warm_median_ns"],
                    quintrit_cold_median_ns=None if optimized is None else optimized["cold_median_ns"],quintrit_warm_median_ns=None if optimized is None else optimized["warm_median_ns"])
        assert all(p["steps"][1]["weight_uploads"]==1 and p["final_live_bytes"]==0 for p in pairs)
        results.append(result)
    receipt=dict(schema=1,status="E29_REGISTERED_MATRIX_48_PAIRS_PASS",distinct_cases=16,pairs=48,repeats_per_case=3,actual_gpu_launches=96,actual_output_bytes=sum(r["outputs_bytes"] for r in entries),sensor_samples=sum(r["sensor_samples"] for r in entries),role_cleanup_observations=144,
                 root_bulk_audit="pending; all native per-case and independent client checks passed",production_ready=False,
                 cold_to_first_result_scope="logical preparation + context initialization + first GPU API call; component sum excludes unmatched overhead; pair wall is the separately measured complete two-call interval",
                 archive=archive.name,archive_sha256=sha(archive.read_bytes()),canonical_receipt_stream_sha256=sha(joined),entries=entries,configurations=results)
    (fixtures/"e29-matrix-timing-receipt.json").write_text(json.dumps(receipt,sort_keys=True,indent=2)+"\n")
    print("E29_MATRIX_REVALIDATED",receipt["pairs"],receipt["actual_gpu_launches"],receipt["actual_output_bytes"],receipt["sensor_samples"],receipt["archive_sha256"])
    for r in results:
        print(r["id"], *(round(v/1e6,3) if v is not None else None for v in (r["phase"]["cold"]["api_wall_ns"]["median_ns"],r["phase"]["warm"]["api_wall_ns"]["median_ns"],r["timing"]["pair_wall_ns"]["median_ns"],r["cpu_packed_warm_median_ns"],r["quintrit_warm_median_ns"])))
if __name__=="__main__":main()
