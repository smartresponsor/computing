"""Byte-level independent packed-group custody/selection check (no inference)."""
import hashlib,json,sys
from pathlib import Path
import numpy as np
def sha(p):
 with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def read(p):return json.loads(p.read_bytes())
def chunk(f,o,n,h):
 f.seek(o);b=f.read(n);assert len(b)==n and hashlib.sha256(b).hexdigest()==h;return b
if __name__=="__main__":
 d,parent,out=map(Path,sys.argv[1:]);s=read(d/"selection.json");assert sha(d/"selection.json")=="6c57a9f588a16f9dd603d20cec2e5733ee5f62b331fbdc6afbb6841918b0a872"
 p=read(parent/"selection.json");assert sha(parent/"selection.json")=="95b6255569d78de02bd8607ef13e668b3e99b2b72f8fe75d803a89c4d65e8b50"
 t=parent/"int4-train.json";assert sha(t)==p["arms"]["int4"]["train_sha256"];r=read(t);rows=sorted(r["matrices"],key=lambda v:v["name"])
 for f,h in r["final_stream_sha256"].items():assert sha(parent/f)==h
 summary={}
 for m,a in s["arms"].items():
  p=read(d/f"{m}-pack.json")
  mask=np.unpackbits(np.frombuffer((d/f"{m}.map").read_bytes(),np.uint8),bitorder="little").astype(bool)
  raw=np.frombuffer((d/f"{m}.ratios").read_bytes(),np.uint8);ri=np.stack((raw&3,(raw>>2)&3,(raw>>4)&3,(raw>>6)&3),axis=1).reshape(-1)
  assert not ri[a["groups"]:].any()
  k=j=0
  with (parent/"int4.codes").open("rb") as bi,(parent/"int4.scales").open("rb") as bs,(d/f"{m}.int4").open("rb") as i,(d/f"{m}.pentary").open("rb") as q,(d/f"{m}.scales").open("rb") as sc:
   for x,(v,z) in enumerate(zip(rows,p["matrices"])):
    assert v["name"]==z["name"];g=v["groups"];m0=mask[k:k+g];k+=g;n=int(m0.sum())
    baseline=np.frombuffer(chunk(bi,v["code_offset"],v["code_bytes"],v["code_sha256"]),np.uint8).reshape(g,32)
    scale=np.frombuffer(chunk(bs,v["scale_offset"],v["scale_bytes"],v["scale_sha256"]),"<f2").copy()
    candidate=d/f"candidate-{x:03}.npz";assert sha(candidate)==s["candidates"][x]["file_sha256"]
    with np.load(candidate,allow_pickle=False) as v0:
     assert baseline[~m0].tobytes()==chunk(i,z["int4_offset"],z["int4_bytes"],z["int4_sha256"])
     assert v0["codes"][m0].tobytes()==chunk(q,z["pentary_offset"],z["pentary_bytes"],z["pentary_sha256"])
     scale[m0]=v0["scales"][m0];assert scale.tobytes()==chunk(sc,z["scale_offset"],z["scale_bytes"],z["scale_sha256"])
     assert np.array_equal(v0["ratio"][m0],ri[j:j+n]);j+=n
   assert k==1658880 and j==a["groups"] and not i.read(1) and not q.read(1) and not sc.read(1)
  summary[m]=dict(status="BYTE_PARITY_PASS",groups=k,pentary_groups=j,unchanged_int4_groups=k-j,pack_receipt_sha256=sha(d/f"{m}-pack.json"))
 assert not out.exists();out.write_text(json.dumps(dict(status="GROUP_BYTE_PARITY_PASS",selection_sha256="6c57a9f588a16f9dd603d20cec2e5733ee5f62b331fbdc6afbb6841918b0a872",modes=summary),indent=2,sort_keys=True)+"\n");print(json.dumps(summary))
