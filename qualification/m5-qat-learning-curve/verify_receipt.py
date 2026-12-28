"""Independent receipt and paired statistics check (no model execution)."""
import json,hashlib,math,sys
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent
PIN="a371b9cf1ca89e6640715893de03ca0bb96a518292af76265d98c5977a8e65e8"
TEACHER="41baf2651f721371236c983aa0bd9449f7cdce9b90bcef22456c6730696e4334"
MODES=("reference","fixed-24","adaptive-24","int4-24","fixed-48","adaptive-48","int4-48","prior-int4")
ARMS=("fixed","adaptive","int4")
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def read(p):return json.loads(p.read_bytes())
def ids():
    n=5153;ex=set(np.linspace(0,n-1,64,dtype=np.int64));p=[]
    for i in range(64):
        j=(2*i+1)*n//128
        while j in ex or j in p:j+=1
        p.append(j)
    ex|=set(p)
    for _ in range(3):
        pool=[j for j in range(n) if j not in ex];ex|={pool[(2*i+1)*len(pool)//256] for i in range(128)}
    assert len(ex)==512
    pool=[j for j in range(n) if j not in ex];return [pool[(2*i+1)*len(pool)//256] for i in range(128)]
def summarize(e,train):
    n=np.array([v["count"] for v in e["reference"]["rows"]]);assert n.sum()==10374
    ds=np.random.default_rng(20261228).integers(0,128,(10000,128));nn=n[ds].sum(1)
    for k,r in e.items():
        assert r["status"]=="CONTINUATION_EVAL_PASS" and r["mode"]==k and r["trained_selection_sha256"]==PIN
        assert r["tokens"]==n.sum() and r["eval_token_sha256"]==e["reference"]["eval_token_sha256"]
        assert [v["document"] for v in r["rows"]]==ids() and np.array_equal(n,[v["count"] for v in r["rows"]])
        assert all(math.isfinite(v["nll"]) and 0<=v["top1"]<=v["count"] for v in r["rows"])
        assert math.isclose(r["perplexity"],math.exp(sum(v["nll"] for v in r["rows"])/n.sum()),rel_tol=1e-12)
        assert math.isclose(r["top1"],sum(v["top1"] for v in r["rows"])/n.sum(),abs_tol=1e-12)
        assert r["peak_rss_kib"]<3600000
        size=269030016 if k=="reference" else 113095296 if "int4" in k else 91530276 if "adaptive" in k else 91529856
        assert r["projected_tensor_bytes"]==size
    def delta(terms):
        l=np.zeros(128);t=np.zeros(128)
        for mode,sign in terms:
            l+=sign*np.array([v["nll"] for v in e[mode]["rows"]]);t+=sign*np.array([v["top1"] for v in e[mode]["rows"]])
        return dict(ppl_ratio=float(np.exp(l.sum()/n.sum())),ppl_ratio_ci95=np.quantile(np.exp(l[ds].sum(1)/nn),[.025,.975]).tolist(),top1_delta=float(t.sum()/n.sum()),top1_delta_ci95=np.quantile(t[ds].sum(1)/nn,[.025,.975]).tolist())
    improve={}
    for a in ARMS:
        x=delta([(a+"-48",1),(a+"-24",-1)]);x["improvement_pass"]=x["ppl_ratio_ci95"][1]<1 and x["top1_delta_ci95"][0]>=-.01;improve[a]=x
    gap=delta([("adaptive-48",1),("int4-48",-1),("adaptive-24",-1),("int4-24",1)])
    gap["gap_narrowing_pass"]=gap["ppl_ratio_ci95"][1]<1 and gap["top1_delta_ci95"][0]>=-.01
    near={}
    for k in ("int4-48","prior-int4"):
        x=delta([("adaptive-48",1),(k,-1)]);x["near_int4_pass"]=x["ppl_ratio_ci95"][1]<=1.05 and x["top1_delta_ci95"][0]>=-.01;near[k]=x
    for a,r in train.items():
        assert r["status"]=="CONTINUATION_COMPLETE_48" and r["teacher_sha256"]==TEACHER and [x["step"] for x in r["steps"]]==list(range(24,48))
        assert len(r["matrices"])==210 and sum(v["groups"] for v in r["matrices"])==1658880 and sum(v["elements"] for v in r["matrices"])==106168320
        assert all(v["scale_bytes"]==v["groups"]*2 and v["code_bytes"]==v["groups"]*(32 if a=="int4" else 19) for v in r["matrices"])
        assert all(math.isfinite(s["loss"]) and s["rss_kib"]<3600000 for s in r["steps"])
    return dict(improvement=improve,gap_narrowing=gap,near_int4=near,adaptive_vs_fixed_48=delta([("adaptive-48",1),("fixed-48",-1)]),tokens=int(n.sum()),documents=128)
if __name__=="__main__":
    assert sha(HERE/"trained-selection.json")==PIN and sha(HERE/"teacher-receipt.json")==TEACHER
    if len(sys.argv)==3:
        d,out=map(Path,sys.argv[1:]);sel=read(d/"trained-selection.json");assert sha(d/"trained-selection.json")==PIN
        teacher=read(d/"teacher-receipt.json");assert sha(d/"teacher-receipt.json")==TEACHER and sha(d/"train-blocks.npy")==teacher["blocks_sha256"]
        for i,h in enumerate(teacher["teacher_logprob_sha256"]):assert sha(d/f"teacher-{i:02}.npy")==h
        train={}
        for a in ARMS:
            p=d/f"{a}-train.json";assert sha(p)==sel["arms"][a]["train_receipt_sha256"];r=read(p);train[a]=r
            prev=sha(d.parent/"adaptive-qat-v1"/f"{a}-segment-24.json")
            for e in range(28,49,4):
                p=d/f"{a}-segment-{e:02}.json";s=read(p);assert s["prior_segment_sha256"]==prev and s["checkpoint_sha256"]==sha(d/f"{a}-checkpoint-{e:02}.safetensors")
                assert s["teacher_sha256"]==TEACHER and s["steps"]==r["steps"][e-28:e-24]
                prev=sha(p);assert r["segments"][(e-28)//4]["sha256"]==prev
            for f,h in r["final_stream_sha256"].items():assert sha(d/f)==h
        ev={m:read(d/f"eval-{m}.json") for m in MODES};r=dict(status="M5_QAT_LEARNING_CURVE_COMPLETE",selection_commit="f0c5ab85088d5072a20176a5fc8aa14a0c2cd391",selection_sha256=PIN,train=train,evals=ev,summary=summarize(ev,train))
        assert not out.exists();out.write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
    else:
        r=read(Path(sys.argv[1]));assert summarize(r["evals"],r["train"])==r["summary"]
    print(json.dumps(r["summary"],indent=2))

