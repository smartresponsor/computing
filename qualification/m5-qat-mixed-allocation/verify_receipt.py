"""Independent DP, custody and paired evaluation verification."""
import hashlib,json,math,sys,collections
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent
SEL="fc020d3fbe7e2bb679a44ee775129f067aaf9eabfc2d35306bcf4c97e8762e7d"
CAL="7a9bd82467cdb20f993cba8f32b29cdaf36a4bf3dd0b780bfe594c6836c50223"
COMMIT="07131adb39b958c2b5819234967bd65e8c9e1fdd"
BUDGETS=(32,64,128,256,480);UNIT=22464
MODES=("reference","int4","prior-int4","adaptive-all")+tuple(f"mix{k}" for k in BUDGETS)
def read(p):return json.loads(p.read_bytes())
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def ids():
    n=5153;ex=set(np.linspace(0,n-1,64,dtype=np.int64));p=[]
    for i in range(64):
        j=(2*i+1)*n//128
        while j in ex or j in p:j+=1
        p.append(j)
    ex|=set(p)
    for _ in range(5):
        pool=[j for j in range(n) if j not in ex];ex|={pool[(2*i+1)*len(pool)//256] for i in range(128)}
    assert len(ex)==768
    pool=[j for j in range(n) if j not in ex];return [pool[(2*i+1)*len(pool)//256] for i in range(128)]
def validate(s):
    assert s["status"]=="QAT_MIXED_FROZEN" and s["calibration_sha256"]==CAL and len(s["ablation_rows"])==210
    rows=s["ablation_rows"];base=sum(x["nll"] for x in s["baseline"]);assert sum(x["count"] for x in s["baseline"])==508
    assert len({x["name"] for x in rows})==210
    for x in rows:
        assert x["units"] in (1,3,8) and x["saved_bytes"]==x["units"]*UNIT-2
        assert len(x["rows"])==4 and sum(v["count"] for v in x["rows"])==508
        assert math.isclose(sum(v["nll"] for v in x["rows"])-base,x["delta_nll"],abs_tol=1e-12)
    dp=[None]*(max(BUDGETS)+1);dp[0]=(0.,())
    for x in sorted(rows,key=lambda v:v["name"]):
        u=x["units"]
        for j in range(max(BUDGETS),u-1,-1):
            if dp[j-u] is not None:
                d,t=dp[j-u];v=(d+x["delta_nll"],t+(x["name"],))
                if dp[j] is None or v<dp[j]:dp[j]=v
    for k in BUDGETS:
        v=s["arms"][f"mix{k}"];assert list(dp[k][1])==v["chosen"] and dp[k][0]==v["proxy_delta_nll"] and v["saved_bytes"]==k*UNIT-2*len(v["chosen"])
    by={x["name"]:x for x in rows};assert set(s["arms"])==set(MODES)
    for k,v in s["arms"].items():
        if v["chosen"] is not None:assert len(set(v["chosen"]))==len(v["chosen"]) and v["saved_bytes"]==sum(by[n]["saved_bytes"] for n in v["chosen"])
def summarize(s,e):
    validate(s);assert set(e)==set(MODES)
    base=e["int4"];n=np.array([r["count"] for r in base["rows"]]);assert len(n)==128 and n.sum()==10177
    ds=np.random.default_rng(20261228).integers(0,128,(10000,128));nn=n[ds].sum(1)
    for mode,r in e.items():
        assert r["mode"]==mode and r["status"]=="QAT_MIXED_EVAL_PASS" and r["selection_sha256"]==SEL and r["eval_token_sha256"]==base["eval_token_sha256"]
        assert [x["document"] for x in r["rows"]]==ids() and np.array_equal(n,[x["count"] for x in r["rows"]])
        assert all(math.isfinite(v["nll"]) and 0<=v["top1"]<=v["count"] for v in r["rows"])
        assert r["tokens"]==n.sum() and math.isclose(r["perplexity"],math.exp(sum(v["nll"] for v in r["rows"])/n.sum()),rel_tol=1e-12)
        assert math.isclose(r["top1"],sum(v["top1"] for v in r["rows"])/n.sum(),abs_tol=1e-12)
        size=269030016 if mode=="reference" else 113095296 if mode=="prior-int4" else 113095296-s["arms"][mode]["saved_bytes"]
        assert r["projected_tensor_bytes"]==size and r["peak_rss_kib"]<3600000
        assert sum(v["count"] for v in r["confirmation"])==508 and len(r["confirmation"])==4
    def compare(a,b):
        a=e[a];b=e[b];l=np.array([x["nll"]-y["nll"] for x,y in zip(a["rows"],b["rows"])]);t=np.array([x["top1"]-y["top1"] for x,y in zip(a["rows"],b["rows"])])
        return dict(ppl_ratio=a["perplexity"]/b["perplexity"],ppl_ratio_ci95=np.quantile(np.exp(l[ds].sum(1)/nn),[.025,.975]).tolist(),top1_delta=a["top1"]-b["top1"],top1_delta_ci95=np.quantile(t[ds].sum(1)/nn,[.025,.975]).tolist())
    results={}
    for mode in MODES:
        r=e[mode];v=s["arms"][mode];a=dict(perplexity=r["perplexity"],top1=r["top1"],projected_tensor_bytes=r["projected_tensor_bytes"],confirmation_ppl=math.exp(sum(x["nll"] for x in r["confirmation"])/508),confirmation_top1=sum(x["top1"] for x in r["confirmation"])/508)
        if v["chosen"] is not None:
            a["matrices"]=len(v["chosen"]);a["components"]=dict(collections.Counter(x.split(".")[-1] for x in v["chosen"]));a["saved_bytes"]=v["saved_bytes"];a["saving_fraction"]=v["saved_bytes"]/113095296
            a["proxy_delta_nll"]=v["proxy_delta_nll"]
            # Separate confirmation set; delta differs both by interaction and data.
            a["confirmation_delta_nll"]=sum(x["nll"] for x in r["confirmation"])-sum(x["nll"] for x in base["confirmation"])
            a["comparison"]={b:compare(mode,b) for b in ("int4","prior-int4")}
            for c in a["comparison"].values():c["near_pass"]=c["ppl_ratio_ci95"][1]<=1.05 and c["top1_delta_ci95"][0]>=-.01
            a["dual_near_pass"]=all(c["near_pass"] for c in a["comparison"].values())
            a["practical_pass"]=a["dual_near_pass"] and a["saving_fraction"]>=.05
        results[mode]=a
    candidates=[(v["saved_bytes"],k) for k,v in results.items() if k.startswith("mix") and v["dual_near_pass"]]
    matched=[(v["saved_bytes"],k) for k,v in results.items() if k.startswith("mix") and v["comparison"]["int4"]["near_pass"]]
    return dict(documents=128,tokens=int(n.sum()),max_dual_qualified=max(candidates,default=None),max_matched_qualified=max(matched,default=None),practical_pass=any(v.get("practical_pass",False) for k,v in results.items() if k.startswith("mix")),results=results)
if __name__=="__main__":
    if len(sys.argv)==3:
        d,out=map(Path,sys.argv[1:]);assert sha(d/"selection.json")==SEL and sha(d/"calibration.json")==CAL
        s=read(d/"selection.json");assert sha(d/"blocks.npy")==read(d/"calibration.json")["blocks_sha256"]
        paths=[d/f"tune-{j:03}.json" for j in range(0,210,15)];assert [sha(p) for p in paths]==s["tune_sha256"]
        b=[read(p) for p in paths];assert [x for r in b for x in r["matrices"]]==s["ablation_rows"] and all(r["baseline"]==s["baseline"] and r["calibration_sha256"]==CAL for r in b)
        e={m:read(d/f"eval-{m}.json") for m in MODES}
        r=dict(status="M5_QAT_MIXED_COMPLETE",selection_commit=COMMIT,selection_sha256=SEL,selection=s,evals=e,receipt_sha256={p.name:sha(p) for p in sorted(d.glob("*.json"))},summary=summarize(s,e))
        assert not out.exists();out.write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
    else:
        r=read(Path(sys.argv[1]));assert r["selection_commit"]==COMMIT and r["selection_sha256"]==SEL
        recompute=summarize(r["selection"],r["evals"]);assert json.loads(json.dumps(recompute))==r["summary"]
    print(json.dumps(r["summary"],indent=2))
