"""Independent structural, chain and paired statistics verifier."""
import hashlib,json,math,sys
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent
PIN="95b6255569d78de02bd8607ef13e668b3e99b2b72f8fe75d803a89c4d65e8b50";TEACHER="4df5d40d3fb0d8400dec7787e74644423f746352e2072c243724808868bac91f";COMMIT="48faaf6080af4d8bf259016cc7d3eaec222d6151"
ALLOC="fc020d3fbe7e2bb679a44ee775129f067aaf9eabfc2d35306bcf4c97e8762e7d"
MODES=("reference","prior-int4","int4-72","mixed-72","int4-96","mixed-96")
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
 for _ in range(6):
  pool=[j for j in range(n) if j not in ex];ex|={pool[(2*i+1)*len(pool)//256] for i in range(128)}
 assert len(ex)==896
 pool=[j for j in range(n) if j not in ex];return [pool[(2*i+1)*len(pool)//256] for i in range(128)]
def summarize(e,train):
 n=np.array([x["count"] for x in e["reference"]["rows"]]);assert len(n)==128 and n.sum()==10492
 ds=np.random.default_rng(20261228).integers(0,128,(10000,128));nn=n[ds].sum(1)
 for k,r in e.items():
  assert r["status"]=="JOINT_EVAL_PASS" and r["mode"]==k and r["selection_sha256"]==PIN and r["eval_token_sha256"]==e["reference"]["eval_token_sha256"]
  assert r["tokens"]==n.sum() and [x["document"] for x in r["rows"]]==ids() and np.array_equal(n,[x["count"] for x in r["rows"]])
  assert all(math.isfinite(x["nll"]) and 0<=x["top1"]<=x["count"] for x in r["rows"])
  assert math.isclose(r["perplexity"],math.exp(sum(x["nll"] for x in r["rows"])/n.sum()),rel_tol=1e-12)
  assert math.isclose(r["top1"],sum(x["top1"] for x in r["rows"])/n.sum(),abs_tol=1e-12)
  assert r["peak_rss_kib"]<3600000 and r["projected_tensor_bytes"]==(269030016 if k=="reference" else 107344675 if k.startswith("mixed") else 113095296)
 def delta(terms):
  l=np.zeros(128);t=np.zeros(128)
  for m,sign in terms:
   l+=sign*np.array([x["nll"] for x in e[m]["rows"]]);t+=sign*np.array([x["top1"] for x in e[m]["rows"]])
  return dict(ppl_ratio=float(np.exp(l.sum()/n.sum())),ppl_ratio_ci95=np.quantile(np.exp(l[ds].sum(1)/nn),[.025,.975]).tolist(),top1_delta=float(t.sum()/n.sum()),top1_delta_ci95=np.quantile(t[ds].sum(1)/nn,[.025,.975]).tolist())
 imp={a:delta([(a+"-96",1),(a+"-72",-1)]) for a in ("mixed","int4")}
 for r in imp.values():r["recovery_pass"]=r["ppl_ratio_ci95"][1]<1 and r["top1_delta_ci95"][0]>=-.01
 gap=delta([("mixed-96",1),("int4-96",-1),("mixed-72",-1),("int4-72",1)])
 near={}
 for k in ("int4-72","int4-96","prior-int4"):
  r=delta([("mixed-96",1),(k,-1)]);r["near_pass"]=r["ppl_ratio_ci95"][1]<=1.05 and r["top1_delta_ci95"][0]>=-.01;near[k]=r
 p=HERE.parent/"m5-qat-mixed-allocation/selection.json";assert sha(p)==ALLOC;chosen=set(read(p)["arms"]["mix256"]["chosen"])
 for a,r in train.items():
  assert r["status"]=="JOINT_COMPLETE_96" and r["allocation_sha256"]==ALLOC and r["teacher_sha256"]==TEACHER and len(r["segments"])==12
  assert [v["step"] for v in r["steps"]]==list(range(72,96)) and sum(x["targets"] for x in r["steps"])==3072
  assert all(v["lr"]==[.005,.0025] and math.isfinite(v["loss"]) and v["rss_kib"]<3600000 for v in r["steps"])
  rows=r["matrices"];assert len(rows)==len({v["name"] for v in rows})==210 and sum(v["groups"] for v in rows)==1658880 and sum(v["elements"] for v in rows)==106168320
  assert {v["name"] for v in rows if v["format"]=="adaptive"}==(chosen if a=="mixed" else set())
  co=so=ro=0
  for v in rows:
   assert v["code_offset"]==co and v["scale_offset"]==so and v["code_bytes"]==v["groups"]*(19 if v["format"]=="adaptive" else 32) and v["scale_bytes"]==v["groups"]*2
   co+=v["code_bytes"];so+=v["scale_bytes"]
   if v["format"]=="adaptive":assert v["ratio_offset"]==ro and v["ratio_bytes"]==2;ro+=2
  assert r["projected_tensor_bytes"]==56693376+co+so+ro+(27 if a=="mixed" else 0)
 saving=(113095296-107344675)/113095296
 return dict(documents=128,tokens=int(n.sum()),recovery=imp,gap=gap,near=near,saving_fraction=saving,practical_pass=saving>=.05 and all(r["near_pass"] for r in near.values()))
if __name__=="__main__":
 assert sha(HERE/"selection.json")==PIN and sha(HERE/"teacher-receipt.json")==TEACHER
 if len(sys.argv)==3:
  d,out=map(Path,sys.argv[1:]);p=d/"selection.json";assert sha(p)==PIN;sel=read(p);t=read(d/"teacher-receipt.json");assert sha(d/"teacher-receipt.json")==TEACHER and sha(d/"blocks.npy")==t["blocks_sha256"]
  for j,h in enumerate(t["teacher_logprob_sha256"]):assert sha(d/f"teacher-{j:02}.npy")==h
  train={}
  for a in ("mixed","int4"):
   p=d/f"{a}-train.json";assert sha(p)==sel["arms"][a]["train_sha256"];r=read(p);train[a]=r;prev=None
   for e in range(74,97,2):
    p=d/f"{a}-segment-{e}.json";x=read(p);assert x["prior_segment_sha256"]==prev and x["checkpoint_sha256"]==sha(d/f"{a}-checkpoint-{e}.safetensors") and x["teacher_sha256"]==TEACHER and x["steps"]==r["steps"][e-74:e-72];prev=sha(p);assert r["segments"][(e-74)//2]["sha256"]==prev
   for f,h in r["final_stream_sha256"].items():assert sha(d/f)==h
  ev={m:read(d/f"eval-{m}.json") for m in MODES};r=dict(status="M5_JOINT_MIXED_COMPLETE",selection_commit=COMMIT,selection_sha256=PIN,train=train,evals=ev,summary=summarize(ev,train));assert not out.exists();out.write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
 else:
  r=read(Path(sys.argv[1]));assert summarize(r["evals"],r["train"])==r["summary"]
 print(json.dumps(r["summary"],indent=2))
