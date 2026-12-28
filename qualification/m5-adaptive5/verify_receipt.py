"""Offline adaptive5 receipt verification."""
import json,hashlib,math,sys
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent
SEL="b720246b0b90b9cb50e87518b495280b1ef0cee4e531e87a2cd7b453e7236621"
MODES=("reference","fixed","adaptive","int4","qat-pentary","qat-int4");ARMS=("fixed","adaptive","int4")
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
 e=old|set(p);pool=[j for j in range(n) if j not in e]
 prior=[pool[(2*i+1)*len(pool)//256] for i in range(128)]
 ex=e|set(prior);assert len(ex)==256
 pool=[j for j in range(n) if j not in ex];out=[pool[(2*i+1)*len(pool)//256] for i in range(128)]
 assert len(set(out))==128 and not ex.intersection(out);return out
def verify_selection(s):
 assert s["status"]=="ADAPTIVE_CODEBOOKS_FROZEN_BEFORE_EVAL" and set(s["arms"])==set(ARMS)
 b=s["arms"];m={v["name"]:v for v in b["fixed"]["matrices"]};hist={};summary={}
 for a,x in b.items():
  rr=x["matrices"];assert len(rr)==210 and set(v["name"] for v in rr)==set(m)
  assert sum(v["groups"] for v in rr)==1658880 and sum(v["elements"] for v in rr)==106168320
  assert all(v["code_bytes"]==v["groups"]*(32 if a=="int4" else 19) and v["scale_bytes"]==v["groups"]*2 for v in rr)
  assert x["projected_tensor_bytes"]==56693376+sum(v["code_bytes"]+v["scale_bytes"]+v.get("ratio_bytes",0) for v in rr)
  assert math.isclose(x["weighted_sse"],sum(v["weighted_sse"] for v in rr),rel_tol=1e-12)
  assert math.isclose(x["weighted_energy"],sum(v["weighted_energy"] for v in rr),rel_tol=1e-12)
  summary[a]=dict(projected_tensor_bytes=x["projected_tensor_bytes"],weighted_sse=x["weighted_sse"],weighted_energy=x["weighted_energy"],frobenius_relative_error=math.sqrt(sum(v["sse"] for v in rr)/sum(v["energy"] for v in rr)))
  for v in rr:
   assert v["weighted_sse"]>=0 and v["weighted_energy"]>=0
   if a=="adaptive":
    r=v["ratio"];assert r in (1.25,1.5,2.,2.5,3.,4.) and v["ratio_bytes"]==2
    assert [k["ratio"] for k in v["trials"]]==[1.25,1.5,2.,2.5,3.,4.]
    best=min(v["trials"],key=lambda z:(z["objective"],z["ratio"]))
    assert r==best["ratio"] and v["weighted_sse"]==best["objective"]
    assert v["weighted_sse"]<=m[v["name"]]["weighted_sse"] and next(k["objective"] for k in v["trials"] if k["ratio"]==2.)==m[v["name"]]["weighted_sse"]
    hist[str(r)]=hist.get(str(r),0)+1
   elif a=="fixed":assert v["ratio"]==2.
   else:assert v["ratio"] is None
 assert hist==s["ratio_counts"]
 assert b["fixed"]["projected_tensor_bytes"]==91529856 and b["adaptive"]["projected_tensor_bytes"]==91530276 and b["int4"]["projected_tensor_bytes"]==113095296
 return summary
def compare(a,b,draws):
 ra,rb=a["rows"],b["rows"];n=np.array([r["count"] for r in ra]);assert np.array_equal(n,[r["count"] for r in rb])
 nn=n[draws].sum(1);d=np.array([x["nll"]-y["nll"] for x,y in zip(ra,rb)]);t=np.array([x["top1"]-y["top1"] for x,y in zip(ra,rb)])
 return dict(ppl_ratio=a["perplexity"]/b["perplexity"],ppl_ratio_ci95=np.quantile(np.exp(d[draws].sum(1)/nn),[.025,.975]).tolist(),top1_delta=a["top1"]-b["top1"],top1_delta_ci95=np.quantile(t[draws].sum(1)/nn,[.025,.975]).tolist(),bytes_saved=b["projected_tensor_bytes"]-a["projected_tensor_bytes"])
def result(s,e):
 fit=verify_selection(s);assert set(e)==set(MODES);ref=e["reference"];expected_ids=ids()
 for a,r in e.items():
  assert r["status"]=="ADAPTIVE_EVAL_PASS" and r["mode"]==a and r["selection_sha256"]==SEL
  assert r["eval_token_sha256"]==ref["eval_token_sha256"] and [x["document"] for x in r["rows"]]==expected_ids
  assert [x["count"] for x in r["rows"]]==[x["count"] for x in ref["rows"]];n=r["tokens"]
  assert n==sum(v["count"] for v in r["rows"])==10339 and r["peak_rss_kib"]<3600000
  assert all(0<=v["top1"]<=v["count"] and math.isfinite(v["nll"]) for v in r["rows"])
  assert math.isclose(math.exp(sum(v["nll"] for v in r["rows"])/n),r["perplexity"],rel_tol=1e-12)
  assert math.isclose(sum(v["top1"] for v in r["rows"])/n,r["top1"],abs_tol=1e-12)
  assert r["projected_tensor_bytes"]==({"reference":269030016,"fixed":91529856,"adaptive":91530276,"int4":113095296,"qat-pentary":91529856,"qat-int4":113095296}[a])
 ds=np.random.default_rng(20261228).integers(0,128,(10000,128))
 v=compare(e["adaptive"],e["fixed"],ds);v["adaptive_benefit_pass"]=v["ppl_ratio_ci95"][1]<1 and v["top1_delta_ci95"][0]>=-.01
 near={}
 for a in ("fixed","adaptive","qat-pentary"):
  for b in ("int4","qat-int4"):
   x=compare(e[a],e[b],ds);x["near_int4_pass"]=x["ppl_ratio_ci95"][1]<=1.05 and x["top1_delta_ci95"][0]>=-.01;near[f"{a}_vs_{b}"]=x
 return dict(fit=fit,ratio_counts=s["ratio_counts"],adaptive_vs_fixed=v,adaptive_vs_qat_pentary=compare(e["adaptive"],e["qat-pentary"],ds),near_int4=near,documents=128,tokens=10339,peak_rss_kib=max(r["peak_rss_kib"] for r in e.values()))
if __name__=="__main__":
 a=sys.argv[1:];assert len(a) in (1,2);selp=HERE/"selection.json";assert digest(selp)==SEL;s=read(selp)
 if len(a)==2:
  d,out=map(Path,a);assert digest(d/"selection.json")==SEL
  batches=[d/f"fit-{n:03}.json" for n in range(0,210,30)];assert [digest(p) for p in batches]==s["fit_receipt_sha256"]
  for p in batches:
   b=read(p);start=b["start"];assert b["status"]=="ADAPTIVE_FIT_BATCH_PASS"
   for arm,exts in b["stream_sha256"].items():
    assert b["arm_stats"][arm]==[{k:v for k,v in x.items() if k!="batch"} for x in s["arms"][arm]["matrices"] if x["batch"]==start]
    for ext,h in exts.items():assert digest(d/f"{arm}-{start:03}.{ext}")==h
  e={m:read(d/f"eval-{m}.json") for m in MODES}
  r=dict(status="M5_ADAPTIVE5_SCREEN_COMPLETE",selection_sha256=SEL,selection_commit="949ea310aba28bf220f9e0482d068543fb0bf333",evals=e,local_receipts_sha256={p.name:digest(p) for p in sorted(d.glob("*.json"))},summary=result(s,e))
  out.write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
 else:
  r=read(Path(a[0]));assert r["status"]=="M5_ADAPTIVE5_SCREEN_COMPLETE";assert result(s,r["evals"])==r["summary"]
 print("ADAPTIVE_RECEIPT_VERIFIED",json.dumps(r["summary"],sort_keys=True))

