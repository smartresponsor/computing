"""Independent group-map, packed-stream, and paired statistics verification."""
import hashlib,json,math,sys
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent
PIN="6c57a9f588a16f9dd603d20cec2e5733ee5f62b331fbdc6afbb6841918b0a872";CAL="ee31288f722e1a22b0d5f7a8177a2a716436b7ad123fcef68c98e356e1ded963";COMMIT="4fd914816dbb1193fa205d02c0045729d23662bf";N=1658880;BASE=113095296;MAP=N//8
B={"group1":.01,"group2p5":.025,"group5":.05,"group10":.10,"random5":.05}
MODES=("reference","prior-int4","int4-96","mixed-96")+tuple(B)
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
 for _ in range(7):
  pool=[j for j in range(n) if j not in ex];ex|={pool[(2*i+1)*len(pool)//256] for i in range(128)}
 assert len(ex)==1024
 pool=[j for j in range(n) if j not in ex];return [pool[(2*i+1)*len(pool)//256] for i in range(128)]
def verify(s,pack):
 assert s["status"]=="GROUP_SELECTION_FROZEN" and s["calibration_sha256"]==CAL and len(s["candidates"])==210 and sum(v["groups"] for v in s["candidates"])==N
 for mode,f in B.items():
  a=s["arms"][mode];p=pack[mode];k=a["groups"]
  assert p["mode"]==mode and p["selection_sha256"]==PIN and p["status"]=="GROUP_PACKED"
  assert a["saved_bytes"]==13*k-MAP-math.ceil(k/4) and a["saved_bytes"]>=f*BASE and 13*(k-1)-MAP-math.ceil((k-1)/4)<f*BASE
  assert p["projected_tensor_bytes"]==a["projected_tensor_bytes"]==BASE-a["saved_bytes"]
  assert len(p["matrices"])==210 and sum(v["groups"] for v in p["matrices"])==N and sum(v["pentary_groups"] for v in p["matrices"])==k
  i=j=l=0
  for v,src in zip(p["matrices"],s["candidates"]):
   assert v["name"]==src["name"] and v["groups"]==src["groups"]
   assert v["int4_offset"]==i and v["pentary_offset"]==j and v["scale_offset"]==l
   assert v["int4_bytes"]==32*(v["groups"]-v["pentary_groups"]) and v["pentary_bytes"]==19*v["pentary_groups"] and v["scale_bytes"]==2*v["groups"]
   i+=v["int4_bytes"];j+=v["pentary_bytes"];l+=v["scale_bytes"]
  assert 56693376+i+j+l+MAP+math.ceil(k/4)==a["projected_tensor_bytes"]
def summarize(s,pack,e):
 verify(s,pack);assert set(e)==set(MODES)
 n=np.array([r["count"] for r in e["reference"]["rows"]]);assert len(n)==128 and n.sum()==10522
 ds=np.random.default_rng(20261228).integers(0,128,(10000,128));nn=n[ds].sum(1)
 for mode,r in e.items():
  assert r["status"]=="GROUP_EVAL_PASS" and r["mode"]==mode and r["selection_sha256"]==PIN and r["eval_token_sha256"]==e["reference"]["eval_token_sha256"]
  assert r["tokens"]==n.sum() and [x["document"] for x in r["rows"]]==ids() and np.array_equal(n,[x["count"] for x in r["rows"]])
  assert all(math.isfinite(x["nll"]) and 0<=x["top1"]<=x["count"] for x in r["rows"])
  assert math.isclose(r["perplexity"],math.exp(sum(x["nll"] for x in r["rows"])/n.sum()),rel_tol=1e-12) and math.isclose(r["top1"],sum(x["top1"] for x in r["rows"])/n.sum(),abs_tol=1e-12)
  size=269030016 if mode=="reference" else 107344675 if mode=="mixed-96" else BASE if mode in ("prior-int4","int4-96") else s["arms"][mode]["projected_tensor_bytes"]
  assert r["projected_tensor_bytes"]==size and r["peak_rss_kib"]<3600000 and sum(x["count"] for x in r["confirmation"])==1016
 def compare(a,b):
  a,b=e[a],e[b];l=np.array([x["nll"]-y["nll"] for x,y in zip(a["rows"],b["rows"])]);t=np.array([x["top1"]-y["top1"] for x,y in zip(a["rows"],b["rows"])])
  return dict(ppl_ratio=a["perplexity"]/b["perplexity"],ppl_ratio_ci95=np.quantile(np.exp(l[ds].sum(1)/nn),[.025,.975]).tolist(),top1_delta=a["top1"]-b["top1"],top1_delta_ci95=np.quantile(t[ds].sum(1)/nn,[.025,.975]).tolist())
 out={}
 for m in B:
  a=s["arms"][m];v=dict(saving_fraction=a["saved_bytes"]/BASE,groups=a["groups"],near={b:compare(m,b) for b in ("int4-96","prior-int4")})
  for x in v["near"].values():x["near_pass"]=x["ppl_ratio_ci95"][1]<=1.05 and x["top1_delta_ci95"][0]>=-.01
  v["dual_pass"]=all(x["near_pass"] for x in v["near"].values());v["practical_pass"]=v["dual_pass"] and v["saving_fraction"]>=.05;out[m]=v
 equal=compare("group5","random5");equal["benefit_pass"]=equal["ppl_ratio_ci95"][1]<1 and equal["top1_delta_ci95"][0]>=-.01
 return dict(documents=128,tokens=int(n.sum()),near=out,ranked_vs_random5=equal,group5_vs_mixed96=compare("group5","mixed-96"),primary_practical_pass=out["group5"]["practical_pass"])
if __name__=="__main__":
 assert sha(HERE/"selection.json")==PIN and sha(HERE/"calibration.json")==CAL
 if len(sys.argv)==3:
  d,out=map(Path,sys.argv[1:]);assert sha(d/"selection.json")==PIN and sha(d/"calibration.json")==CAL;s=read(d/"selection.json");c=read(d/"calibration.json")
  assert sha(d/"blocks.npy")==c["blocks_sha256"] and sha(d/"moments.npz")==c["moments_sha256"]
  paths=[d/f"fit-{j:03}.json" for j in range(0,210,10)];assert [sha(p) for p in paths]==s["fit_receipt_sha256"]
  b=[read(p) for p in paths];assert [x for r in b for x in r["matrices"]]==s["candidates"]
  score=[]
  for v in s["candidates"]:
   p=d/f"candidate-{v['index']:03}.npz";assert sha(p)==v["file_sha256"]
   with np.load(p,allow_pickle=False) as z:score.append(z["score"])
  score=np.concatenate(score);rank=np.lexsort((np.arange(N),score));random=np.random.default_rng(20261228).permutation(N)
  pack={}
  for m,a in s["arms"].items():
   p=d/f"{m}.map";assert sha(p)==a["map_sha256"];mask=np.unpackbits(np.frombuffer(p.read_bytes(),np.uint8),bitorder="little").astype(bool)
   want=np.zeros(N,bool);want[(random if m=="random5" else rank)[:a["groups"]]]=True;assert np.array_equal(mask,want)
   r=read(d/f"{m}-pack.json");pack[m]=r
   for f,h in r["files"].items():assert sha(d/f)==h
   assert (d/f"{m}.int4").stat().st_size==32*(N-a["groups"]) and (d/f"{m}.pentary").stat().st_size==19*a["groups"] and (d/f"{m}.scales").stat().st_size==2*N and (d/f"{m}.ratios").stat().st_size==math.ceil(a["groups"]/4)
  e={m:read(d/f"eval-{m}.json") for m in MODES};r=dict(status="M5_GROUP_ALLOCATION_COMPLETE",selection_commit=COMMIT,selection_sha256=PIN,selection=s,pack=pack,evals=e,summary=summarize(s,pack,e))
  assert not out.exists();out.write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
 else:
  r=read(Path(sys.argv[1]));assert summarize(r["selection"],r["pack"],r["evals"])==r["summary"]
 print(json.dumps(r["summary"],indent=2))
