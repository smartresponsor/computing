#!/usr/bin/env python3
"""Materialize sealed F3 source inputs into a disposable loader archive."""
import hashlib
import json
import sys
from pathlib import Path
import shutil
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from verify_fixtures import verify,read_fixed
from fixtures import CUBIN
def sha(b):return hashlib.sha256(b).hexdigest()
def main():
    root,cubin,src,receipt=map(Path,sys.argv[1:])
    manifest=verify(root)
    assets=src/"f3-assets";assets.mkdir()
    registry=src/"bin"/"f3-worker";registry.mkdir()
    raw=cubin.read_bytes()
    if len(raw)!=27560 or sha(raw)!=CUBIN:raise ValueError("CUBIN")
    (assets/"f3-sm75.cubin").write_bytes(raw)
    cases=[];rs=["use computing_ptx_sm75::Fixture;","pub(super) const CASES:&[Fixture]=&["]
    for c in manifest["cases"]:
        cid=c["id"];out=assets/cid;out.mkdir()
        blobs={k:read_fixed(root/cid/(k+".bin"),meta["bytes"],meta) for k,meta in c["payloads"].items()}
        for k,raw in blobs.items():(out/(k+".bin")).write_bytes(raw)
        combined=sha(blobs["weight"]+blobs["scale"])
        row=dict(id=cid,alphabet="pentary",layout=c["arm"],shape=[c["B"],c["M"],c["K"]],packed_sha256=combined,scale_sha256=sha(blobs["scale"]),w_sha256=sha(blobs["weight"]),x_sha256=sha(blobs["x"]),y_sha256=sha(blobs["expected"]),packed_bytes=len(blobs["weight"])+len(blobs["scale"]),expected_device_bytes_with_canaries=c["device_bytes"],output_elements=c["output_count"],min_repeats=3)
        cases.append(row)
        arm=("group22","group19","blocks8","predecoded").index(c["arm"])
        rs.append(f'Fixture {{ id:"{cid}",arm:{arm},m:{c["M"]},k:{c["K"]},b:{c["B"]},')
        for field,file in [("weight","weight"),("scale","scale"),("x","x"),("y","expected")]:rs.append(f'{field}:include_bytes!("../../f3-assets/{cid}/{file}.bin"),')
        for field,key in [("w_sha","w_sha256"),("s_sha","scale_sha256"),("packed_sha","packed_sha256"),("x_sha","x_sha256"),("y_sha","y_sha256")]:rs.append(f'{field}:"{row[key]}",')
        rs.append("},")
    rs.append("];")
    (registry/"registry.rs").write_text("\n".join(rs)+"\n")
    result={"schema":1,"status":"F3_HELD_WORKER_REGISTRY","live_authorized":False,"production_ready":False,"device_cap_bytes":64*1024*1024,"source_manifest_sha256":sha((root/"manifest.json").read_bytes()),"cubin_sha256":CUBIN,"cases":cases}
    receipt.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    # Worker binds the generated combined-weight registry; external case scope
    # and source-manifest hashes must be independently pinned at activation.
    (registry/"manifest-pin.txt").write_text(sha(receipt.read_bytes()))
    print("F3_WORKER_ASSETS",len(cases),sha(receipt.read_bytes()))
if __name__=="__main__":main()
