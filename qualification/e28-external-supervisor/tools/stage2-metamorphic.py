#!/usr/bin/env python3
"""Offline fixed E28 metamorphic fixtures and actual-output relation verification."""
from __future__ import annotations
import argparse
import dataclasses
import hashlib
import json
import runpy
import struct
from pathlib import Path

ROOT=Path(__file__).resolve().parent
M=runpy.run_path(str(ROOT/"stage2-matrix.py"))
BASE_SHA="c206639742e9312dc8063e70b2d12d680a35f98723caa17acb3a86104461ab08"
def sha(data):return hashlib.sha256(data).hexdigest()
def need(ok,why):
    if not ok:raise ValueError(why)
def fixtures():
    need(sha((ROOT.parent/"fixtures/e28-matrix-v1.json").read_bytes())==BASE_SHA,"BASE_MANIFEST_PIN")
    src={c.id:c for c in M["fixtures"]()}
    cs=[];relations=[]
    for kind in ("ternary","pentary"):
        prefix=f"meta-{kind}-"
        def add(name,base,**kw):
            c=dataclasses.replace(base,id=prefix+name,stage=2,witness="pending",**kw)
            cs.append(c)
            return c.id
        def relation(op,base,parts,**params):
            relations.append(dict(alphabet=kind,operation=op,base=base,parts=parts,**params))
        base=src[f"s2-{kind}-random"]; sign=src[f"s2-{kind}-b3"]
        full=add("base",base); small=add("sign-base",sign)
        rows=[add(f"batch-{i}",base,b=1,x=base.x[i*base.k:(i+1)*base.k]) for i in range(base.b)]
        relation("batch-independence",full,rows)
        relation("negate",full,[add("neg-w",base,w=tuple(-v for v in base.w))],side="weights")
        need(-128 not in sign.x,"UNREPRESENTABLE_NEGATION")
        relation("negate",small,[add("neg-x",sign,x=tuple(-v for v in sign.x))],side="activations")
        relation("equal",small,[add("neg-both",sign,x=tuple(-v for v in sign.x),w=tuple(-v for v in sign.w))],variant="both-negated")
        def select(lo,hi):
            return dict(k=hi-lo,x=tuple(v for i in range(base.b) for v in base.x[i*base.k+lo:i*base.k+hi]),w=tuple(v for i in range(base.m) for v in base.w[i*base.k+lo:i*base.k+hi]))
        for cut in (M["spec"](kind)[1],32):
            relation("split-k",full,[add(f"split-{cut}-lo",base,**select(0,cut)),add(f"split-{cut}-hi",base,**select(cut,base.k))],cut=cut)
        kpad=64-base.k
        relation("equal",full,[add("pad-k64",base,k=64,x=tuple(v for i in range(base.b) for v in (*base.x[i*base.k:(i+1)*base.k],*([0]*kpad))),w=tuple(v for i in range(base.m) for v in (*base.w[i*base.k:(i+1)*base.k],*([0]*kpad))))],variant="zero-pad-k")
        relation("pad-m",full,[add("pad-m32",base,m=32,w=base.w+(0,)*((32-base.m)*base.k))],batch=base.b,rows=base.m,padded_rows=32)
        perm=list(range(base.k-1,-1,-1))
        def permute(values,rows):return tuple(values[i*base.k+j] for i in range(rows) for j in perm)
        relation("equal",full,[add("reverse-k",base,x=permute(base.x,base.b),w=permute(base.w,base.m))],variant="joint-k-permutation")
    need(len(cs)==30 and len(relations)==18 and len({c.id for c in cs})==len(cs),"FIXTURE_COUNT")
    return cs,relations
def check_relation(r,outs):
    y=outs[r["base"]];parts=[outs[p] for p in r["parts"]];op=r["operation"]
    if op=="batch-independence": ok=tuple(v for x in parts for v in x)==y
    elif op=="negate":ok=len(parts)==1 and parts[0]==tuple(-v for v in y)
    elif op=="equal":ok=len(parts)==1 and parts[0]==y
    elif op=="split-k":ok=len(parts)==2 and all(len(p)==len(y) for p in parts) and tuple(a+b for a,b in zip(*parts))==y
    elif op=="pad-m":
        p=parts[0];b,m,pm=r["batch"],r["rows"],r["padded_rows"]
        ok=len(p)==b*pm and tuple(p[i*pm+j] for i in range(b) for j in range(m))==y and all(p[i*pm+j]==0 for i in range(b) for j in range(m,pm))
    else:raise ValueError("UNKNOWN_RELATION")
    need(ok,"RELATION_FAILURE:"+r["alphabet"]+":"+op+":"+str(r["parts"]))
def manifest():
    cs,rs=fixtures();outs={c.id:M["oracle"](c) for c in cs}
    for r in rs:check_relation(r,outs)
    return dict(schema=1,seed=M["SEED"],generator="e28-metamorphic-v1-derived-from-fixed-stage2",base_matrix_sha256=BASE_SHA,live_authorized=False,production_ready=False,device_cap_bytes=M["CAP"],cases=[M["entry"](c) for c in cs],relations=rs,status="OFFLINE_FIXTURES_ONLY_NOT_GPU_QUALIFICATION")
def canonical():return json.dumps(manifest(),sort_keys=True,indent=2)+"\n"
def oracle_input():
    cs,_=fixtures();out=bytearray(b"E28MAT01"+struct.pack("<I",len(cs)))
    for c in cs:
        name=c.id.encode("ascii");packed=M["pack"](c)
        out.extend(struct.pack("<I",len(name))+name+struct.pack("<BIII",M["spec"](c.kind)[0],c.b,c.m,c.k))
        out.extend(M["i8"](c.x)+M["i8"](c.w)+struct.pack("<I",len(packed))+packed+M["i64"](M["oracle"](c)))
    return bytes(out)
def verify_outputs(receipts):
    """Validate actual observed i64 bytes, then each relation for each repeat."""
    cs,rs=fixtures();expected={c.id:M["entry"](c) for c in cs};by={}
    for receipt in receipts:
        k=receipt["fixture"],receipt["repeat"];e=expected.get(k[0])
        need(e is not None and type(k[1]) is int and 1<=k[1]<=3 and k not in by,"UNKNOWN_DUPLICATE_OR_REPEAT")
        raw=bytes.fromhex(receipt["output_i64le"])
        need(receipt["status"]=="GPU_STAGE2_CASE_PASS_NOT_FULL_QUALIFICATION" and receipt["live_authorized"] is True and len(raw)==e["output_elements"]*8 and sha(raw)==receipt["output_sha256"]==e["y_sha256"],"OUTPUT_OR_CUSTODY")
        need(all(receipt[z] in ("removed","empty") for z in ("sensor_cleanup","worker_cleanup","coordinator_cleanup")),"CLEANUP")
        by[k]=tuple(v[0] for v in struct.iter_unpack("<q",raw))
    need(set(by)=={(c.id,r) for c in cs for r in range(1,4)},"INCOMPLETE_COVERAGE")
    for rep in range(1,4):
        outs={c.id:by[c.id,rep] for c in cs}
        for r in rs:check_relation(r,outs)
    return {"status":"METAMORPHIC_RELATIONS_VERIFIED_FROM_SUPPLIED_RECEIPTS","fixtures":len(cs),"runs":len(by),"relations":len(rs),"relation_repeats":len(rs)*3}
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    g=ap.add_mutually_exclusive_group();g.add_argument("--emit-oracle-input",type=Path);g.add_argument("--check",type=Path);g.add_argument("--verify-output-receipts",type=Path)
    args=ap.parse_args()
    if args.emit_oracle_input:
        with args.emit_oracle_input.open("xb") as out:out.write(oracle_input())
    elif args.check:
        need(args.check.read_text()==canonical(),"METAMORPHIC_MANIFEST_DRIFT");print("E28_METAMORPHIC_OFFLINE_MANIFEST_PASS")
    elif args.verify_output_receipts:
        print(json.dumps(verify_outputs(json.loads(args.verify_output_receipts.read_text())),sort_keys=True))
    else:print(canonical(),end="")
if __name__=="__main__":main()
