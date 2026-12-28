"""Offline verification of matrix-selection and held-out receipt, no model execution."""
import json,math,sys,hashlib
from pathlib import Path
import numpy as np
BUDGETS=(32,96,240,480);UNIT=17280
MODES=("reference","int4","block96","matrix96","block480","matrix480","matrix32","matrix240")
SEL="2909016eaffd4efbc823a3df94de085835df07916211f043f745047c44ad630b"
def read(p):return json.loads(p.read_bytes())
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def prev_and_new():
    n=5153;old=set(np.linspace(0,n-1,64,dtype=np.int64).tolist());prior=[]
    for i in range(64):
        j=(2*i+1)*n//128
        while j in old or j in prior:j+=1
        prior.append(j)
    exclude=old|set(prior);eligible=[x for x in range(n) if x not in exclude]
    ids=[eligible[(2*i+1)*len(eligible)//256] for i in range(128)]
    assert len(set(ids))==128 and not exclude.intersection(ids)
    return ids
def verify_selection(s):
    assert s["status"]=="MATRIX_ASSIGNMENTS_FROZEN_BEFORE_FINAL_EVAL";rows=s["ablation_rows"]
    assert len(rows)==210 and len({r["name"] for r in rows})==210
    base=sum(r["nll"] for r in s["baseline"]); assert sum(r["count"] for r in s["baseline"])==508
    for r in rows:
        assert r["units"] in (1,3,8) and r["saved_bytes"]==r["units"]*UNIT
        assert len(r["rows"])==4 and math.isclose(sum(x["nll"] for x in r["rows"])-base,r["delta_nll"],abs_tol=1e-12)
    costs={r["name"]:r for r in rows}
    assert set(s["arms"])==set(MODES)
    best=[None]*(1+max(BUDGETS));best[0]=(0.0,())
    for n,r in sorted(costs.items()):
        u=r["units"]
        for j in range(max(BUDGETS),u-1,-1):
            if best[j-u] is not None:
                d,t=best[j-u];cand=(d+r["delta_nll"],t+(n,))
                if best[j] is None or cand<best[j]:best[j]=cand
    for k in BUDGETS:
        v=s["arms"][f"matrix{k}"];assert list(best[k][1])==v["chosen"] and best[k][0]==v["proxy_delta_nll"]
    for mode,v in s["arms"].items():
        if v["chosen"] is not None:
            assert len(set(v["chosen"]))==len(v["chosen"])
            assert sum(costs[n]["saved_bytes"] for n in v["chosen"])==v["saved_bytes"]
    assert s["arms"]["matrix96"]["saved_bytes"]==s["arms"]["block96"]["saved_bytes"]==96*UNIT
    assert s["arms"]["matrix480"]["saved_bytes"]==s["arms"]["block480"]["saved_bytes"]==480*UNIT

def compare(a,b,draws):
    ra,rb=a["rows"],b["rows"];n=np.array([r["count"] for r in ra]);assert np.array_equal(n,[r["count"] for r in rb])
    nn=n[draws].sum(1);d=np.array([x["nll"]-y["nll"] for x,y in zip(ra,rb)])
    t=np.array([x["top1"]-y["top1"] for x,y in zip(ra,rb)])
    return dict(ppl_ratio=a["perplexity"]/b["perplexity"],ppl_ratio_ci95=np.quantile(np.exp(d[draws].sum(1)/nn),[.025,.975]).tolist(),
       top1_delta=a["top1"]-b["top1"],top1_delta_ci95=np.quantile(t[draws].sum(1)/nn,[.025,.975]).tolist(),
       bytes_saved=b["projected_tensor_bytes"]-a["projected_tensor_bytes"])
def result(s,e):
    verify_selection(s)
    assert set(e)==set(MODES);ref=e["int4"];ids=prev_and_new()
    for a,r in e.items():
        assert r["status"]=="MATRIX_FINAL_EVAL_PASS" and r["mode"]==a and r["selection_sha256"]==SEL
        assert r["eval_token_sha256"]==ref["eval_token_sha256"] and [x["document"] for x in r["rows"]]==ids
        assert [x["count"] for x in r["rows"]]==[x["count"] for x in ref["rows"]]
        n=sum(v["count"] for v in r["rows"]);assert n==r["tokens"]==10384
        assert all(0<=v["top1"]<=v["count"] and math.isfinite(v["nll"]) for v in r["rows"])
        assert math.isclose(math.exp(sum(v["nll"] for v in r["rows"])/n),r["perplexity"],rel_tol=1e-12)
        assert math.isclose(sum(v["top1"] for v in r["rows"])/n,r["top1"],abs_tol=1e-12)
        assert r["peak_rss_kib"]<3600000
        assert r["projected_tensor_bytes"]==(269030016 if a=="reference" else 113095296-s["arms"][a]["saved_bytes"])
    ds=np.random.default_rng(20261228).integers(0,128,(10000,128));near={};equal={}
    for a in MODES:
        if a in ("reference","int4"):continue
        v=compare(e[a],ref,ds);v["near_int4_pass"]=v["ppl_ratio_ci95"][1]<=1.05 and v["top1_delta_ci95"][0]>=-.01;near[a]=v
    for k in (96,480):
        v=compare(e[f"matrix{k}"],e[f"block{k}"],ds);assert v["bytes_saved"]==0
        v["matrix_benefit_pass"]=v["ppl_ratio_ci95"][1]<1 and v["top1_delta_ci95"][0]>=-.01;equal[str(k)]=v
    return dict(near_int4=near,equal_bytes=equal,documents=128,tokens=10384,peak_rss_kib=max(r["peak_rss_kib"] for r in e.values()))
if __name__=="__main__":
    args=sys.argv[1:];assert len(args) in (1,2)
    if len(args)==2:
        d,out=map(Path,args);f=d/"selection.json";assert digest(f)==SEL;s=read(f)
        batches=[d/f"tune-{n:03}.json" for n in range(0,210,30)]
        assert [digest(p) for p in batches]==s["tune_receipt_sha256"]
        b=[read(p) for p in batches]
        assert all(x["status"]=="MATRIX_TUNE_BATCH_PASS" and x["baseline"]==s["baseline"] and x["tune_token_sha256"]==s["tune_token_sha256"] for x in b)
        assert [v for x in b for v in x["matrices"]]==s["ablation_rows"]
        e={a:read(d/f"eval-{a}.json") for a in MODES}
        combined=dict(status="M5_MATRIX_ALLOCATION_SCREEN_COMPLETE",selection_commit="df372ae43841df5982001b1d1a78ddd9d990c5d5",
          selection_sha256=SEL,selection=s,evals=e,local_receipts_sha256={p.name:digest(p) for p in sorted(d.glob("*.json"))},summary=result(s,e))
        out.write_text(json.dumps(combined,indent=2,sort_keys=True)+"\n")
    else:
        combined=read(Path(args[0]));assert combined["status"]=="M5_MATRIX_ALLOCATION_SCREEN_COMPLETE"
        assert result(combined["selection"],combined["evals"])==combined["summary"]
    print("MATRIX_RECEIPT_VERIFIED",json.dumps(combined["summary"],sort_keys=True))

