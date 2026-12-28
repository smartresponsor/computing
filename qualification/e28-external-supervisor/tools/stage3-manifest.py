#!/usr/bin/env python3
"""Stage 3 exact immutable manifest from the independent CPU reference."""
import argparse
import hashlib
import json
from pathlib import Path
SHAPES=((1024,1024),(2560,2560),(6912,2560),(2560,6912))
CAP=64*1024*1024
def digest(raw):return hashlib.sha256(raw).hexdigest()
def read(path,size):
    if path.stat().st_size!=size:raise ValueError(f"SIZE {path}")
    with path.open("rb") as f:raw=f.read(size+1)
    if len(raw)!=size:raise ValueError(f"SIZE {path}")
    return raw
def manifest(data,e04):
    historical={}
    for row in json.loads(e04.read_text())["raw_csv"].splitlines():
        if row.startswith("hash,"):
            _,m,k,w,x,y=row.split(",");historical[int(m),int(k)]=(w,x,y)
    if set(historical)!=set(SHAPES):raise ValueError("E04_SHAPES")
    cases=[]
    for m,k in SHAPES:
        for kind,group in (("ternary",5),("pentary",3)):
            tag=f"s3-{kind}-{m}x{k}";w=read(data/(tag+".w.i8"),m*k);x4=read(data/(tag+".x.i8"),4*k);y4=read(data/(tag+".y.i64le"),4*m*8)
            packed=read(data/(tag+".packed.u8"),m*((k+group-1)//group))
            wh,xh,yh=map(digest,(w,x4,y4))
            if kind=="ternary" and (wh,xh,yh)!=historical[m,k]:raise ValueError(f"E04_CONTINUITY {tag}")
            for b in (1,4):
                x=x4[:b*k];y=y4[:b*m*8];allocated=len(x)+len(packed)+len(y)+64
                if allocated>CAP:raise ValueError("DEVICE_CAP")
                cases.append(dict(id=f"{tag}-b{b}",stage=3,alphabet=kind,shape=[b,m,k],x_sha256=digest(x),w_sha256=wh,packed_sha256=digest(packed),y_sha256=digest(y),output_elements=b*m,expected_values=None,expected_device_bytes_with_canaries=allocated,transport="stage3-full-output",min_repeats=3,status="pending",e04_identical_ternary=(kind=="ternary")))
    return dict(schema=1,seed=20261220,generator="e04-xorshift64-v1; weights low-byte modulo alphabet, then four signed-byte activation rows, B1 prefix",device_cap_bytes=CAP,live_authorized=False,production_ready=False,cases=cases,status="OFFLINE_FIXTURES_ONLY_NOT_GPU_QUALIFICATION")
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("data",type=Path);ap.add_argument("e04",type=Path);args=ap.parse_args()
    print(json.dumps(manifest(args.data,args.e04),sort_keys=True,indent=2))
if __name__=="__main__":main()
