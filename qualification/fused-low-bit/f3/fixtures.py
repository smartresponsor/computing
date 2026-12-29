#!/usr/bin/env python3
"""Offline-only fixed F3 payload registry; no GPU, no admission grant."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

N=1658880
PINS={
 "group22":(22,"e88ecb4c0cbbea8744404e59c48825fac3fdb77f7987c1223dc0981e94f77536"),
 "group19":(19,"045b06ef27a6dcf1ae9a149c3d04211b73ba3e4df2a595cd25d8f31286946cee"),
 "blocks8":(19,"1581267b457141ca5d1b04f768a246ccf33eec29243cc2a54de4e6c57531a467"),
 "scale":(2,"0e0c9155cf8950222aad52afc6934761168b50b41911c8c93ea15eb31fb6ad98"),
}
CUBIN="f43b63f3b06a92131c4e3f5392cc54b2783ad57ee498fd1467c072010e47b2d6"
ARMS=("group22","group19","blocks8","predecoded")
SHAPES=((576,1536),(1536,576))
def need(ok,why):
    if not ok: raise ValueError(why)
def sha(data):return hashlib.sha256(data).hexdigest()
def digest(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def metadata(raw):return {"bytes":len(raw),"sha256":sha(raw)}
LUT=[bytes((v%5,v//5%5,v//25)) for v in range(125)]
def decode22(raw):
    need(len(raw)==22 and all(x<125 for x in raw[:21]) and 60<=raw[21]<=64,"GROUP22")
    return b"".join(LUT[x] for x in raw[:21])+bytes([raw[21]-60])
def digits(n,k):
    out=bytearray()
    for _ in range(k): n,r=divmod(n,5);out.append(r)
    need(n==0,"NONCANONICAL")
    return bytes(out)
def decode19(raw):
    return digits(int.from_bytes(raw[:8],"little"),27)+digits(int.from_bytes(raw[8:16],"little"),27)+digits(int.from_bytes(raw[16:],"little"),10)
def decode8(raw):
    n=int.from_bytes(raw,"little")
    return b"".join(digits((n>>(19*j))&524287,8) for j in range(8))
def scales(raw,K):
    v=[]
    for (h,) in struct.iter_unpack("<H",raw):
        e,m=(h>>10)&31,h&1023
        need(not h&32768 and e!=31,"SCALE")
        a=(1024+m)<<(e-1) if e else m
        need(0<a<=(2**63-1)//(256*K),"SCALE_RANGE")
        v.append(a)
    return v
def activations(B,K):
    seed=20261228
    v=[]
    for _ in range(B*K):
        seed^=(seed<<13)&0xffffffff;seed^=seed>>17;seed^=(seed<<5)&0xffffffff
        v.append(seed%256-128)
    return v
def output(ref,s,x,M,K,B):
    return [
        sum((ref[m*K+k]-2)*x[b*K+k]*s[m*(K//64)+k//64] for k in range(K))
        for b in range(B) for m in range(M)
    ]
def validate_manifest(m):
    need(set(m)=={"status","live_authorized","cubin_sha256","source_pins","cases","schedule","max_pairs","max_launches"},"SCHEMA")
    need(m["status"]=="F3_OFFLINE_FIXTURES_NOT_AUTHORIZATION" and m["live_authorized"] is False and m["cubin_sha256"]==CUBIN,"HOLD")
    need(m["source_pins"]=={k:v[1] for k,v in PINS.items()},"PIN")
    ids=set()
    for c in m["cases"]:
        need(set(c)=={"id","M","K","B","arm","kernel","payloads","device_bytes","output_count"},"CASE_SCHEMA")
        M,K,B,arm=c["M"],c["K"],c["B"],c["arm"]
        need(type(M) is int and type(K) is int and type(B) is int and (M,K) in SHAPES and B in (1,4) and arm in ARMS,"SHAPE_ARM")
        need(c["id"]==f"f3-{M}x{K}-b{B}-{arm}" and c["id"] not in ids and c["kernel"]=="f3_"+arm,"CASE_ID")
        ids.add(c["id"])
        n=M*K//64;stride={"group22":22,"group19":19,"blocks8":19,"predecoded":64}[arm]
        lengths={"weight":n*stride,"scale":n*8,"x":B*K,"expected":B*M*8}
        need(set(c["payloads"])==set(lengths),"PAYLOADS")
        for k,t in c["payloads"].items():
            h=t.get("sha256","")
            need(set(t)=={"sha256","bytes"} and type(t["bytes"]) is int and t["bytes"]==lengths[k] and isinstance(h,str) and len(h)==64 and all(x in "0123456789abcdef" for x in h) and h!="0"*64,"PAYLOAD_METADATA")
        need(c["output_count"]==B*M and c["device_bytes"]==sum(lengths.values())+64 and c["device_bytes"]<=64*1024*1024,"BOUNDS")
    need(len(ids)==16,"CASE_COUNT")
    need(m["max_pairs"]==48 and m["max_launches"]==96 and len(m["schedule"])==48,"RUN_BOUND")
    need(all(type(row["round"]) is int and 1<=row["round"]<=3 and row["id"] in ids and set(row)=={"round","id"} for row in m["schedule"]),"SCHEDULE")
    need({(r["round"],r["id"]) for r in m["schedule"]}=={(r,i) for r in range(1,4) for i in ids},"SCHEDULE_COVERAGE")
    # Same cell/arm-independent expected, activations, scale; weights for same
    # matrix+arm must not change with B. Pin exact source registry separately.
    for M,K in SHAPES:
        for B in (1,4):
            cs=[c for c in m["cases"] if (c["M"],c["K"],c["B"])==(M,K,B)]
            for key in ("scale","x","expected"):need(len({c["payloads"][key]["sha256"] for c in cs})==1,"CROSS_ARM")
        for arm in ARMS:
            cs=[c for c in m["cases"] if (c["M"],c["K"],c["arm"])==(M,K,arm)]
            for key in ("scale","weight"):need(len({c["payloads"][key]["sha256"] for c in cs})==1,"CROSS_BATCH")
def main():
    ap=argparse.ArgumentParser()
    for k in (*PINS,"cubin","output"):ap.add_argument("--"+k,type=Path,required=True)
    a=ap.parse_args()
    need(a.cubin.stat().st_size==27560 and digest(a.cubin)==CUBIN,"CUBIN_PIN")
    raw={}
    for k,(stride,h) in PINS.items():
        p=getattr(a,k);need(p.stat().st_size==N*stride and digest(p)==h,"INPUT_PIN:"+k)
        with p.open("rb") as f:raw[k]=f.read(27648*stride)
    a.output.mkdir(mode=0o700)
    cases=[]
    for matrix,(M,K) in enumerate(SHAPES):
        n=M*K//64;off=matrix*13824
        w={k:raw[k][off*PINS[k][0]:(off+n)*PINS[k][0]] for k in ARMS[:3]}
        d=bytearray()
        for j in range(n):
            q=decode22(w["group22"][j*22:j*22+22])
            need(decode19(w["group19"][j*19:j*19+19])==q and decode8(w["blocks8"][j*19:j*19+19])==q,"LAYOUT_MISMATCH")
            d.extend(q)
        w["predecoded"]=bytes(d)
        s=scales(raw["scale"][off*2:(off+n)*2],K)
        sraw=struct.pack("<"+"q"*len(s),*s)
        for B in (1,4):
            x=activations(B,K);xraw=struct.pack("<"+"b"*len(x),*x)
            y=output(d,s,x,M,K,B);yraw=struct.pack("<"+"q"*len(y),*y)
            for arm in ARMS:
                cid=f"f3-{M}x{K}-b{B}-{arm}";p=a.output/cid;p.mkdir(mode=0o700)
                payloads={"weight":w[arm],"scale":sraw,"x":xraw,"expected":yraw}
                for key,data in payloads.items():
                    f=p/(key+".bin");f.write_bytes(data);f.chmod(0o400)
                    need(digest(f)==sha(data),"READBACK")
                cases.append({"id":cid,"M":M,"K":K,"B":B,"arm":arm,"kernel":"f3_"+arm,"payloads":{k:metadata(v) for k,v in payloads.items()},"device_bytes":sum(map(len,payloads.values()))+64,"output_count":len(y)})
    schedule=[]
    for r in range(3):
        for M,K in SHAPES:
            for B in (1,4):
                for j in range(4):schedule.append({"round":r+1,"id":f"f3-{M}x{K}-b{B}-{ARMS[(r+j)%4]}"})
    m={"status":"F3_OFFLINE_FIXTURES_NOT_AUTHORIZATION","live_authorized":False,"cubin_sha256":CUBIN,"source_pins":{k:v[1] for k,v in PINS.items()},"cases":cases,"schedule":schedule,"max_pairs":48,"max_launches":96}
    validate_manifest(m)
    path=a.output/"manifest.json";path.write_text(json.dumps(m,indent=2,sort_keys=True)+"\n");path.chmod(0o400)
    need(json.loads(path.read_text())==m,"MANIFEST_READBACK")
    print("F3_FIXTURE_REGISTRY_PASS",len(cases),"cases",len(schedule),"pairs",sum(c["output_count"] for c in cases),"scalar outputs","max_device_bytes",max(c["device_bytes"] for c in cases),digest(path))
if __name__=="__main__":main()
