"""Independent adaptive5 QAT checkpoint/metric verifier; no inference."""
import json,hashlib,math,sys
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent
SEL="5372f748761158db74bccb8e02bfa7fb9f6b0b6a35549195110d2328f2bb9a5d"
INITIAL="b720246b0b90b9cb50e87518b495280b1ef0cee4e531e87a2cd7b453e7236621"
TEACHER="e92042bc84b289c889f375e2f7b5f78ec4acb53fa536aa28cce3f9a59c540727"
ARMS=("fixed","adaptive","int4");MODES=("reference","fixed-init","adaptive-init","int4-init","fixed-final","adaptive-final","int4-final","prior-pentary","prior-int4")
def read(p):return json.loads(p.read_bytes())
def digest(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1<<20),b""):h.update(b)
 return h.hexdigest()
def ids():
 n=5153;old=set(np.linspace(0,n-1,64,dtype=np.int64).tolist());p=[]
 for i in range(64):
  j=(2*i+1)*n//128
  while j in old or j in p:j+=1
  p.append(j)
 ex=old|set(p)
 for _ in range(2):
  pool=[j for j in range(n) if j not in ex];prior=[pool[(2*i+1)*len(pool)//256] for i in range(128)];ex|=set(prior)
 assert len(ex)==384
 pool=[j for j in range(n) if j not in ex];out=[pool[(2*i+1)*len(pool)//256] for i in range(128)]
 assert len(set(out))==128 and not ex.intersection(out);return out
def compare(a,b,draws):
 ra,rb=a["rows"],b["rows"];n=np.array([r["count"] for r in ra]);assert np.array_equal(n,[r["count"] for r in rb])
 nn=n[draws].sum(1);d=np.array([x["nll"]-y["nll"] for x,y in zip(ra,rb)]);t=np.array([x["top1"]-y["top1"] for x,y in zip(ra,rb)])
 return dict(ppl_ratio=a["perplexity"]/b["perplexity"],ppl_ratio_ci95=np.quantile(np.exp(d[draws].sum(1)/nn),[.025,.975]).tolist(),
 top1_delta=a["top1"]-b["top1"],top1_delta_ci95=np.quantile(t[draws].sum(1)/nn,[.025,.975]).tolist(),bytes_saved=b["projected_tensor_bytes"]-a["projected_tensor_bytes"])
def train_check(r,sel,arm):
 assert r["status"]=="ADAPTIVE_QAT_COMPLETE_24_STEPS" and r["arm"]==arm and r["selection_sha256"]==INITIAL and r["teacher_sha256"]==TEACHER
 assert [v["step"] for v in r["steps"]]==list(range(24)) and [s["end"] for s in r["segments"]]==list(range(4,25,4))
 assert r["learned_low_rank_parameters"]==2442240 and r["learned_scale_parameters"]==1658880
 assert r["peak_rss_kib"]<3600000 and all(s["rss_kib"]<3600000 and math.isfinite(s["loss"]) and math.isfinite(s["grad_norm"]) for s in r["steps"])
 rr=r["matrices"];assert len(rr)==210 and len(set(v["name"] for v in rr))==210 and sum(v["groups"] for v in rr)==1658880 and sum(v["elements"] for v in rr)==106168320
 assert sum(v["changed_codes"] for v in rr)==r["changed_codes"]==sel["arms"][arm]["changed_codes"] and r["changed_codes"]>0
 assert r["final_stream_sha256"]==sel["arms"][arm]["final_stream_sha256"]
 assert r["projected_tensor_bytes"]==sel["arms"][arm]["projected_tensor_bytes"]==56693376+sum(v["code_bytes"]+v["scale_bytes"]+v.get("ratio_bytes",0) for v in rr)
 assert all(v["code_bytes"]==v["groups"]*(32 if arm=="int4" else 19) and v["scale_bytes"]==v["groups"]*2 for v in rr)
 assert all(v["max_abs_log"]<=.5 for v in rr)
 return dict(changed_codes=r["changed_codes"],projected_tensor_bytes=r["projected_tensor_bytes"],mean_training_loss=sum(s["loss"] for s in r["steps"])/24,wall_seconds=r["wall_seconds"],peak_rss_kib=r["peak_rss_kib"])
def result(sel,train,e):
 assert sel["status"]=="ALL_ADAPTIVE_QAT_FROZEN_BEFORE_EVAL" and sel["initial_selection_sha256"]==INITIAL and sel["teacher_sha256"]==TEACHER
 assert set(train)==set(ARMS) and set(e)==set(MODES)
 tr={a:train_check(train[a],sel,a) for a in ARMS}
 ref=e["reference"];expected_ids=ids()
 sizes={"reference":269030016,"fixed-init":91529856,"adaptive-init":91530276,"int4-init":113095296,"fixed-final":91529856,"adaptive-final":91530276,"int4-final":113095296,"prior-pentary":91529856,"prior-int4":113095296}
 for a,r in e.items():
  assert r["status"]=="ADAPTIVE_QAT_EVAL_PASS" and r["mode"]==a and r["trained_selection_sha256"]==SEL
  assert r["eval_token_sha256"]==ref["eval_token_sha256"] and [x["document"] for x in r["rows"]]==expected_ids
  assert [x["count"] for x in r["rows"]]==[x["count"] for x in ref["rows"]];n=r["tokens"]
  assert n==sum(v["count"] for v in r["rows"])==10154 and r["peak_rss_kib"]<3600000 and r["projected_tensor_bytes"]==sizes[a]
  assert all(0<=v["top1"]<=v["count"] and math.isfinite(v["nll"]) for v in r["rows"])
  assert math.isclose(math.exp(sum(v["nll"] for v in r["rows"])/n),r["perplexity"],rel_tol=1e-12)
  assert math.isclose(sum(v["top1"] for v in r["rows"])/n,r["top1"],abs_tol=1e-12)
 ds=np.random.default_rng(20261228).integers(0,128,(10000,128));v=compare(e["adaptive-final"],e["fixed-final"],ds)
 v["adaptive_benefit_pass"]=v["ppl_ratio_ci95"][1]<1 and v["top1_delta_ci95"][0]>=-.01
 near={}
 for a in ("fixed-final","adaptive-final","prior-pentary"):
  for b in ("int4-init","int4-final","prior-int4"):
   x=compare(e[a],e[b],ds);x["near_int4_pass"]=x["ppl_ratio_ci95"][1]<=1.05 and x["top1_delta_ci95"][0]>=-.01;near[f"{a}_vs_{b}"]=x
 return dict(training=tr,adaptive_vs_fixed=v,adaptive_vs_prior_pentary=compare(e["adaptive-final"],e["prior-pentary"],ds),
   final_vs_initial={a:compare(e[a+"-final"],e[a+"-init"],ds) for a in ARMS},near_int4=near,documents=128,tokens=10154,
   peak_training_rss_kib=max(r["peak_rss_kib"] for r in train.values()),peak_eval_rss_kib=max(r["peak_rss_kib"] for r in e.values()))
if __name__=="__main__":
 a=sys.argv[1:];assert len(a) in (1,2);selp=HERE/"trained-selection.json";assert digest(selp)==SEL;sel=read(selp)
 if len(a)==2:
  d,out=map(Path,a);assert digest(d/"trained-selection.json")==SEL;train={};e={}
  for arm in ARMS:
   p=d/f"{arm}-train.json";assert digest(p)==sel["arms"][arm]["train_receipt_sha256"];r=read(p);train[arm]=r;prev=None
   for end in range(4,25,4):
    p=d/f"{arm}-segment-{end:02}.json";s=read(p);c=d/f"{arm}-checkpoint-{end:02}.safetensors"
    assert s["status"]=="ADAPTIVE_QAT_SEGMENT_PASS" and s["start"]==end-4 and s["end"]==end and s["prior_segment_sha256"]==prev
    assert s["selection_sha256"]==INITIAL and s["teacher_sha256"]==TEACHER and digest(c)==s["checkpoint_sha256"]
    prev=digest(p);assert r["segments"][end//4-1]["sha256"]==prev and r["steps"][end-4:end]==s["steps"]
   for f,h in r["final_stream_sha256"].items():assert digest(d/f)==h
  e={m:read(d/f"eval-{m}.json") for m in MODES}
  r=dict(status="M5_ADAPTIVE_QAT_SCREEN_COMPLETE",trained_selection_sha256=SEL,trained_selection_commit="fb9bc9336e45469ceb2a3e01eb6a5207dc2bc83b",
    training=train,evals=e,local_receipts_sha256={p.name:digest(p) for p in sorted(d.glob("*.json"))},summary=result(sel,train,e))
  out.write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
 else:
  r=read(Path(a[0]));assert r["status"]=="M5_ADAPTIVE_QAT_SCREEN_COMPLETE";assert result(sel,r["training"],r["evals"])==r["summary"]
 print("ADAPTIVE_QAT_RECEIPT_VERIFIED",json.dumps(r["summary"],sort_keys=True))

