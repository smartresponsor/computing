"""Build and verify the frozen FP16 screen evidence (no model inference)."""
import json,sys,hashlib,math
from pathlib import Path
import numpy as np
ARMS=("ternary","pentary","int4","ranked3","ranked15")
MODES=("reference",)+tuple(f"{a}-{b}" for a in ARMS for b in (64,16))
def read(p):return json.loads(p.read_bytes())
def digest(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1048576),b""):h.update(b)
    return h.hexdigest()
def compare(a,b,draws):
    ra,rb=a["rows"],b["rows"]
    n=np.array([r["count"] for r in ra]);assert np.array_equal(n,[r["count"] for r in rb])
    nn=n[draws].sum(1)
    delta=np.array([x["nll"]-y["nll"] for x,y in zip(ra,rb)])
    acc=np.array([x["top1"]-y["top1"] for x,y in zip(ra,rb)])
    ci1=np.quantile(np.exp(delta[draws].sum(1)/nn),[.025,.975]).tolist()
    ci2=np.quantile(acc[draws].sum(1)/nn,[.025,.975]).tolist()
    return dict(ppl_ratio=a["perplexity"]/b["perplexity"],ppl_ratio_ci95=ci1,
      top1_delta=a["top1"]-b["top1"],top1_delta_ci95=ci2,
      bytes_saved=b["projected_tensor_bytes"]-a["projected_tensor_bytes"])
def result(e,au):
    ref=e["reference"]; rows=ref["rows"];assert len(rows)==64
    ids=[r["document"] for r in rows];old=set(np.linspace(0,5152,64,dtype=np.int64).tolist());ix=[]
    for i in range(64):
        j=(2*i+1)*5153//128
        while j in old or j in ix:j+=1
        ix.append(j)
    assert ids==ix and len(set(ids))==64 and not old.intersection(ids)
    assert set(e)==set(MODES) and set(au)=={"ternary","pentary","int4"}
    for a,r in e.items():
        assert r["status"]=="CPU_SCALE_SCREEN_PASS" and r["mode"]==a
        assert r["eval_token_sha256"]==ref["eval_token_sha256"] and r["source_pins"]==ref["source_pins"]
        assert [(v["document"],v["count"]) for v in r["rows"]]==[(v["document"],v["count"]) for v in rows]
        n=sum(v["count"] for v in r["rows"]);assert n==5295 and n==r["tokens"]
        assert math.isclose(math.exp(sum(v["nll"] for v in r["rows"])/n),r["perplexity"],rel_tol=1e-12)
        assert math.isclose(sum(v["top1"] for v in r["rows"])/n,r["top1"],abs_tol=1e-12)
        assert r["peak_rss_kib"]<3600000
        assert all(0<=v["top1"]<=v["count"] and math.isfinite(v["nll"]) for v in r["rows"])
    for a,r in au.items():
        assert r["source_sha256"]==ref["source_pins"][a] and r["status"]=="PACKED_FP16_PAYLOAD_VERIFIED"
        assert r["code_bytes"]==1658880*{"ternary":13,"pentary":22,"int4":32}[a]
        assert r["scale16_bytes"]==3317760 and r["scale64_bytes"]==13271040
        assert len(r["matrices"])==210 and sum(x["groups"] for x in r["matrices"])==1658880
        assert sum(x["scale16_bytes"] for x in r["matrices"])==r["scale16_bytes"]
        assert sum(x["packed_bytes"] for x in r["matrices"])==r["code_bytes"]
        assert r["max_rel_scale_error"]==max(x["max_rel_scale_error"] for x in r["matrices"])
        assert e[a+"-16"]["projected_tensor_bytes"]==56693376+r["code_bytes"]+r["scale16_bytes"]
    assert ref["projected_tensor_bytes"]==269030016
    for a,k in [("ranked3",3),("ranked15",15)]:
        assert e[a+"-16"]["projected_tensor_bytes"]==e["int4-16"]["projected_tensor_bytes"]-k*(1658880//30)*10
    ds=np.random.default_rng(20261228).integers(0,64,(10000,64))
    sc={}
    for a in ARMS:
        x=compare(e[a+"-16"],e[a+"-64"],ds);assert x["bytes_saved"]==9953280
        x["noninferiority_pass"]=x["ppl_ratio_ci95"][1]<=1.01 and x["top1_delta_ci95"][0]>=-.005
        sc[a]=x
    near={}
    for a in ARMS:
        if a=="int4":continue
        x=compare(e[a+"-16"],e["int4-16"],ds);x["near_int4_pass"]=x["ppl_ratio_ci95"][1]<=1.05 and x["top1_delta_ci95"][0]>=-.01
        near[a]=x
    return dict(scale_comparisons=sc,near_int4=near,peak_rss_kib=max(r["peak_rss_kib"] for r in e.values()),tokens=5295,documents=64)
if __name__=="__main__":
    args=sys.argv[1:];assert len(args) in (1,2)
    if len(args)==2:
        d,out=map(Path,args)
        e={a:read(d/f"eval-{a}.json") for a in MODES};au={a:read(d/f"audit-{a}.json") for a in ("ternary","pentary","int4")}
        for a,r in au.items():
            for n,k in [(f"{a}.codes.bin","code_sha256"),(f"{a}.scales-fp16.bin","scale16_sha256")]:assert digest(d/n)==r[k]
        combined=dict(status="M5_SCALE_FP16_SCREEN_COMPLETE",protocol_commit="e59b19429df431b157c9435dca39f5c5ce016d6a",
          evals=e,audits=au,local_receipts_sha256={p.name:digest(p) for p in sorted(d.glob("*.json"))},summary=result(e,au))
        out.write_text(json.dumps(combined,indent=2,sort_keys=True)+"\n")
    else:
        combined=read(Path(args[0]));assert combined["status"]=="M5_SCALE_FP16_SCREEN_COMPLETE"
        assert result(combined["evals"],combined["audits"])==combined["summary"]
    print("FP16_RECEIPT_VERIFIED",json.dumps(combined["summary"],sort_keys=True))

