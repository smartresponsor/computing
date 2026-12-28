"""Independent aggregation of frozen HellaSwag receipts; no model execution."""
import hashlib,json,math,sys
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent
PIN="a1c2dadf7d71a2047b071c4cbc50937eb443b82af5e2c349a4628ac7d636667b"
PRE="e32582afda9eec8d360129bf787b7a1839c48890"
MODES=("reference","fixed-48","adaptive-48","int4-48","fixed-72","adaptive-72","int4-72","int4-24","prior-int4")
def read(p):return json.loads(p.read_bytes())
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def summarize(ev):
    sample=read(HERE/"samples-receipt.json");assert sample["samples_sha256"]==PIN
    ss=sample["rows"];assert len(ss)==128 and [r["row"] for r in ss]==[(2*i+1)*10042//256 for i in range(128)]
    ds=np.random.default_rng(20261228).integers(0,128,(10000,128))
    labels=np.array([r["label"] for r in ss]);n=np.array([r["choice_lengths"][r["label"]]-r["prefix"] for r in ss]);nn=n[ds].sum(1)
    v={};results={}
    for mode in MODES:
        segs=ev[mode];assert len(segs)==4;rows=[];sizes=[]
        for start,seg in zip((0,32,64,96),segs):
            assert seg["status"]=="HELLASWAG_SEGMENT_PASS" and seg["mode"]==mode and seg["start"]==start and seg["samples_sha256"]==PIN
            assert len(seg["rows"])==32 and seg["peak_rss_kib"]<3600000
            rows.extend(seg["rows"]);sizes.append(seg["projected_tensor_bytes"])
        size=269030016 if mode=="reference" else 113095296 if "int4" in mode else 91530276 if "adaptive" in mode else 91529856
        assert sizes==[size]*4
        for r,s in zip(rows,ss):
            assert (r["row"],r["ind"],r["label"])==(s["row"],s["ind"],s["label"])
            assert r["count"]==[i-s["prefix"] for i in s["choice_lengths"]] and len(r["count"])==4 and all(i>0 for i in r["count"])
            assert len(r["nll"])==4 and all(math.isfinite(x) and x>=0 for x in r["nll"])
            assert len(r["top1"])==4 and all(0<=a<=b for a,b in zip(r["top1"],r["count"]))
            assert r["raw_prediction"]==int(np.argmin(r["nll"])) and r["norm_prediction"]==int(np.argmin(np.array(r["nll"])/r["count"]))
        loss=np.array([r["nll"][r["label"]] for r in rows]);top=np.array([r["top1"][r["label"]] for r in rows]);raw=(np.array([r["raw_prediction"] for r in rows])==labels).astype(int);norm=(np.array([r["norm_prediction"] for r in rows])==labels).astype(int)
        v[mode]=(loss,top,raw,norm)
        results[mode]=dict(perplexity=float(np.exp(loss.sum()/n.sum())),top1=float(top.sum()/n.sum()),raw_accuracy=float(raw.mean()),normalized_accuracy=float(norm.mean()),raw_correct=int(raw.sum()),norm_correct=int(norm.sum()),projected_tensor_bytes=size,peak_rss_kib=max(s["peak_rss_kib"] for s in segs))
    def contrast(terms):
        arrays=[sum((sign*v[m][i] for m,sign in terms),np.zeros(128)) for i in range(4)]
        loss,top,raw,norm=arrays
        def ci(x):return np.quantile(x,[.025,.975]).tolist()
        return dict(ppl_ratio=float(np.exp(loss.sum()/n.sum())),ppl_ratio_ci95=ci(np.exp(loss[ds].sum(1)/nn)),top1_delta=float(top.sum()/n.sum()),top1_delta_ci95=ci(top[ds].sum(1)/nn),raw_accuracy_delta=float(raw.mean()),raw_accuracy_delta_ci95=ci(raw[ds].mean(1)),normalized_accuracy_delta=float(norm.mean()),normalized_accuracy_delta_ci95=ci(norm[ds].mean(1)))
    compare={a:contrast([(a+"-72",1),(a+"-48",-1)]) for a in ("fixed","adaptive","int4")}
    for r in compare.values():r["improvement_pass"]=r["ppl_ratio_ci95"][1]<1 and r["normalized_accuracy_delta_ci95"][0]>=-.05
    gap=contrast([("adaptive-72",1),("int4-72",-1),("adaptive-48",-1),("int4-48",1)])
    near={}
    for m in ("int4-72","int4-48","int4-24","prior-int4"):
        r=contrast([("adaptive-72",1),(m,-1)]);r["near_int4_pass"]=r["ppl_ratio_ci95"][1]<=1.05 and r["normalized_accuracy_delta_ci95"][0]>=-.05;near[m]=r
    return dict(documents=128,choices=512,gold_tokens=int(n.sum()),results=results,improvement=compare,gap_change=gap,adaptive_vs_fixed=contrast([("adaptive-72",1),("fixed-72",-1)]),near_int4=near)
if __name__=="__main__":
    if len(sys.argv)==3:
        d,out=map(Path,sys.argv[1:]);assert sha(d/"samples.json")==PIN
        data=read(d/"samples.json");assert sha(d/"validation.parquet")==data["parquet_sha256"] and sha(d/"README.md")==data["dataset_card_sha256"]
        ev={};hashes={}
        for mode in MODES:
            ev[mode]=[]
            for start in (0,32,64,96):
                p=d/f"{mode}-{start:03}.json";hashes[p.name]=sha(p);ev[mode].append(read(p))
        r=dict(status="M5_HELLASWAG_FROZEN_COMPLETE",preregistration=PRE,samples_sha256=PIN,segment_sha256=hashes,evals=ev,summary=summarize(ev))
        assert not out.exists();out.write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
    else:
        r=read(Path(sys.argv[1]));assert r["preregistration"]==PRE and r["samples_sha256"]==PIN and summarize(r["evals"])==r["summary"]
    print(json.dumps(r["summary"],indent=2))
