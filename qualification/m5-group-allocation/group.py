"""Group-level mixed quantization distilled directly from frozen INT4-96."""
import importlib.util,json,math,resource,sys,time
from pathlib import Path
import numpy as np
import pyarrow.parquet as pq
import torch
HERE=Path(__file__).resolve().parent
def local(p,n):
 s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
J=local(HERE.parent/"m5-joint-mixed-qat/joint.py","joint")
M=J.M;Q=J.Q;T=J.T;A=J.A;C=J.C;D=J.D;F=J.F;E=J.E
assert D.file_sha(HERE.parent/"m5-joint-mixed-qat/joint.py")=="156562084c1332cdb19776ea95770c7c05f02e7697389c95f7289d4152bf942c"
PIN="95b6255569d78de02bd8607ef13e668b3e99b2b72f8fe75d803a89c4d65e8b50"
TEACHER="4df5d40d3fb0d8400dec7787e74644423f746352e2072c243724808868bac91f"
N=1658880;BASE=113095296;MAP=N//8;RATIOS=np.array([2.,2.5,3.,4.],dtype=np.float32)
BUDGETS={"group1":.01,"group2p5":.025,"group5":.05,"group10":.10,"random5":.05}
MODES=("reference","prior-int4","int4-96","mixed-96")+tuple(BUDGETS)
def read(p):return json.loads(p.read_bytes())
def work(root):return root/"group-mixed-v1"
def starts(root):
 p=J.work(root)/"teacher-receipt.json";assert D.file_sha(p)==TEACHER
 r=read(p);prior=r["excluded_starts"]+r["train_row_starts"]
 eligible=[i for i in range(0,36655,64) if all(abs(i-j)>=64 for j in prior)]
 out=[eligible[i] for i in np.linspace(0,len(eligible)-1,24,dtype=np.int64)]
 assert len(set(out))==24 and min(b-a for a,b in zip(out,out[1:]))>=64
 return out,prior
def source(root):
 d=J.work(root);p=d/"selection.json";assert D.file_sha(p)==PIN;sel=read(p);p=d/"int4-train.json";assert D.file_sha(p)==sel["arms"]["int4"]["train_sha256"];r=read(p)
 assert r["status"]=="JOINT_COMPLETE_96" and len(r["matrices"])==210
 for f,h in r["final_stream_sha256"].items():assert D.file_sha(d/f)==h
 return d,sel,sorted(r["matrices"],key=lambda v:v["name"])
def collect(root):
 d=work(root);d.mkdir(exist_ok=False);s,prior=starts(root)
 p=root/"calibration-v1/train.parquet";assert D.file_sha(p)==M.M.TRAIN_SHA
 assert D.file_sha(root/"model/model.safetensors")==F.MODEL
 tok,model,mods=C.load(root);rr=pq.read_table(p,columns=["text"])["text"].to_pylist();blocks=[]
 for i in s:
  ids=tok("\n".join(rr[i:i+64]),add_special_tokens=False,verbose=False)["input_ids"];assert len(ids)>=128;blocks.append(ids[:128])
 data=np.array(blocks,dtype="<i8");assert len(set(map(tuple,data)))==24
 for q in (root/"qat-v3/train-blocks.npy",root/"distill-v1/train-blocks.npy",Q.P.work(root)/"train-blocks.npy",Q.work(root)/"train-blocks.npy",M.work(root)/"blocks.npy",J.work(root)/"blocks.npy"):
  assert not {tuple(v[:65]) for v in data}&{tuple(v[:65]) for v in np.load(q,allow_pickle=False)}
 p=d/"blocks.npy";np.save(p,data,allow_pickle=False)
 sums={};counts={};hooks=[]
 def hook(n):
  def f(module,inp):
   x=inp[0].detach().double().reshape(-1,module.in_features);assert torch.isfinite(x).all()
   v=x.square().sum(0);sums[n]=sums.get(n,torch.zeros_like(v))+v;counts[n]=counts.get(n,0)+len(x)
  return f
 for n,m in mods:hooks.append(m.register_forward_pre_hook(hook(n)))
 with torch.inference_mode():
  for b in data[:16]:model(input_ids=torch.from_numpy(b.copy()).view(1,-1),use_cache=False)
 for h in hooks:h.remove()
 assert len(counts)==210 and set(counts.values())=={2048}
 moments={n:(sums[n]/counts[n]).numpy().astype("<f8") for n,_ in mods}
 mp=d/"moments.npz";np.savez(mp,**moments)
 rp=d/"calibration.json";D.write_json(rp,dict(status="GROUP_CALIBRATION_FROZEN",rank_row_starts=s[:16],confirm_row_starts=s[16:],excluded_starts=prior,blocks_sha256=D.file_sha(p),moments_sha256=D.file_sha(mp),tokens_per_matrix=2048,array_sha256={n:T.sha(v.tobytes()) for n,v in moments.items()},parent_selection_sha256=PIN))
 print("GROUP_CALIBRATION_FROZEN",D.file_sha(rp),s,flush=True)
def budget(f):
 k=math.ceil((BASE*f+MAP)/12.75)
 while 13*k-MAP-math.ceil(k/4)<BASE*f:k+=1
 assert 0<k<N
 return k
def fit_group(q,scale,w):
 # Fit four symmetric codebooks to exact INT4 reconstruction, using rounded binary16 scales.
 f=q.astype(np.float32)*scale;w=w.astype(np.float32)
 span=np.max(np.abs(f),axis=1,keepdims=True)
 best=np.full(len(q),np.inf,np.float64);bq=np.zeros(q.shape,np.int8);bs=np.ones((len(q),1),np.float16);br=np.zeros(len(q),np.uint8)
 def trial(s,r,ri):
  nonlocal best,bq,bs,br
  s=np.clip(s,2**-24,65504.).astype(np.float16)
  sv=s.astype(np.float32);y=f/sv;a=np.abs(y)
  z=((a>=.5).astype(np.int8)+(a>=(1+r)/2).astype(np.int8))*np.sign(y).astype(np.int8)
  v=np.where(np.abs(z)==2,np.sign(z)*r,z).astype(np.float32)
  err=np.sum((f-v*sv)**2*w,axis=1,dtype=np.float64)
  win=err<best;best[win]=err[win];bq[win]=z[win];bs[win]=s[win];br[win]=ri
  return v,sv
 for ri,r in enumerate(RATIOS):
  for fac in (.75,1.,1.25):
   v,s=trial(np.where(span>0,span/r*fac,1.),r,ri)
   num=np.sum(f*v*w,axis=1,keepdims=True,dtype=np.float64);den=np.sum(v*v*w,axis=1,keepdims=True,dtype=np.float64)
   refined=np.divide(num,den,out=s.astype(np.float64),where=(num>0)&(den>0))
   trial(refined,r,ri)
  v,s=trial(scale,r,ri)
  num=np.sum(f*v*w,axis=1,keepdims=True,dtype=np.float64);den=np.sum(v*v*w,axis=1,keepdims=True,dtype=np.float64)
  trial(np.divide(num,den,out=s.astype(np.float64),where=(num>0)&(den>0)),r,ri)
 assert np.isfinite(best).all() and (best>=0).all() and np.isfinite(bs).all() and (bs>0).all()
 return bq,bs,br,best
def fit(root,start,pin):
 assert start in range(0,210,10);d=work(root);p=d/"calibration.json";assert D.file_sha(p)==pin;r=read(p)
 mp=d/"moments.npz";assert D.file_sha(mp)==r["moments_sha256"];sd,_,rows=source(root);out=[];t=time.monotonic()
 with np.load(mp,allow_pickle=False) as mo,(sd/"int4.codes").open("rb") as cf,(sd/"int4.scales").open("rb") as sf:
  for j,v in enumerate(rows[start:start+10],start):
   n=v["name"];cb=A.check_file(cf,v["code_offset"],v["code_bytes"],v["code_sha256"]);sb=A.check_file(sf,v["scale_offset"],v["scale_bytes"],v["scale_sha256"])
   raw=np.frombuffer(cb,dtype=np.uint8).reshape(-1,32);q=np.stack((raw&15,raw>>4),axis=2).reshape(-1,64).astype(np.int8)-8
   scale=np.frombuffer(sb,dtype="<f2").astype(np.float32).reshape(-1,1);mom=mo[n];assert T.sha(mom.tobytes())==r["array_sha256"][n] and np.isfinite(mom).all() and (mom>=0).all()
   w=np.tile(mom.reshape(-1,64),(v["shape"][0],1));assert w.shape==q.shape
   z,sc,ri,err=fit_group(q,scale,w)
   packed=T.P.encode((z+2).astype(np.uint8));assert np.array_equal(T.P.decode(packed),z+2)
   p=d/f"candidate-{j:03}.npz";assert not p.exists()
   np.savez(p,codes=np.frombuffer(packed,dtype=np.uint8).reshape(-1,19),scales=sc.reshape(-1),ratio=ri,score=err)
   out.append(dict(index=j,name=n,groups=len(q),file_sha256=D.file_sha(p),score_sum=float(err.sum()),zero_cost=int((err==0).sum())))
 rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss;assert rss<3600000
 p=d/f"fit-{start:03}.json";assert not p.exists();D.write_json(p,dict(status="GROUP_FIT_PASS",start=start,calibration_sha256=pin,matrices=out,peak_rss_kib=rss,seconds=time.monotonic()-t))
 print("GROUP_FIT_PASS",start,len(out),sum(x["groups"] for x in out),flush=True)
def freeze(root,pin):
 d=work(root);b=[read(d/f"fit-{j:03}.json") for j in range(0,210,10)];assert all(x["status"]=="GROUP_FIT_PASS" and x["calibration_sha256"]==pin and len(x["matrices"])==10 for x in b)
 rows=[v for x in b for v in x["matrices"]];assert [v["index"] for v in rows]==list(range(210)) and sum(v["groups"] for v in rows)==N
 scores=[]
 for v in rows:
  p=d/f"candidate-{v['index']:03}.npz";assert D.file_sha(p)==v["file_sha256"]
  with np.load(p,allow_pickle=False) as z:scores.append(z["score"])
 score=np.concatenate(scores);assert len(score)==N and np.isfinite(score).all()
 rank=np.lexsort((np.arange(N),score));rng=np.random.default_rng(20261228);random_order=rng.permutation(N)
 out={}
 for mode,f in BUDGETS.items():
  k=budget(f);mask=np.zeros(N,dtype=np.uint8);mask[(random_order if mode=="random5" else rank)[:k]]=1
  p=d/f"{mode}.map";assert not p.exists();p.write_bytes(np.packbits(mask,bitorder="little").tobytes());assert p.stat().st_size==MAP
  saving=13*k-MAP-math.ceil(k/4);assert saving>=BASE*f
  out[mode]=dict(groups=k,map_sha256=D.file_sha(p),saved_bytes=saving,projected_tensor_bytes=BASE-saving,ranking_score_sum=float(score[mask.astype(bool)].sum()),target_fraction=f)
 p=d/"selection.json";assert not p.exists();D.write_json(p,dict(status="GROUP_SELECTION_FROZEN",parent_selection_sha256=PIN,calibration_sha256=pin,candidates=rows,fit_receipt_sha256=[D.file_sha(d/f"fit-{j:03}.json") for j in range(0,210,10)],arms=out))
 print("GROUP_SELECTION_FROZEN",D.file_sha(p),json.dumps({m:(v["groups"],v["saved_bytes"]) for m,v in out.items()}),flush=True)
def pack(root,mode,pin):
 d=work(root);p=d/"selection.json";assert D.file_sha(p)==pin;sel=read(p);a=sel["arms"][mode]
 mp=d/f"{mode}.map";assert D.file_sha(mp)==a["map_sha256"];mask=np.unpackbits(np.frombuffer(mp.read_bytes(),np.uint8),bitorder="little").astype(bool);assert len(mask)==N and mask.sum()==a["groups"]
 sd,_,rows=source(root);ip=d/f"{mode}.int4";pp=d/f"{mode}.pentary";sp=d/f"{mode}.scales";rp=d/f"{mode}.ratios";offset=0;ratios=[];rec=[]
 with ip.open("xb") as i,pp.open("xb") as p,sp.open("xb") as s,(sd/"int4.codes").open("rb") as ic,(sd/"int4.scales").open("rb") as sc:
  for j,v in enumerate(rows):
   g=v["groups"];m=mask[offset:offset+g];offset+=g
   cb=A.check_file(ic,v["code_offset"],v["code_bytes"],v["code_sha256"]);sb=A.check_file(sc,v["scale_offset"],v["scale_bytes"],v["scale_sha256"])
   q=np.frombuffer(cb,np.uint8).reshape(g,32);scale=np.frombuffer(sb,"<f2").copy()
   f=d/f"candidate-{j:03}.npz";assert D.file_sha(f)==sel["candidates"][j]["file_sha256"]
   with np.load(f,allow_pickle=False) as z:
    a4=q[~m].tobytes();a5=z["codes"][m].tobytes();scale[m]=z["scales"][m];r=z["ratio"][m];ratios.append(r)
   scale_bytes=scale.tobytes()
   rec.append(dict(name=v["name"],groups=g,pentary_groups=int(m.sum()),int4_offset=i.tell(),int4_bytes=len(a4),int4_sha256=T.sha(a4),pentary_offset=p.tell(),pentary_bytes=len(a5),pentary_sha256=T.sha(a5),scale_offset=s.tell(),scale_bytes=len(scale_bytes),scale_sha256=T.sha(scale_bytes)))
   i.write(a4);p.write(a5);s.write(scale_bytes)
 assert offset==N
 ri=np.concatenate(ratios);assert len(ri)==a["groups"] and (ri<4).all()
 padded=np.pad(ri,(0,(-len(ri))%4));z=(padded[::4]|(padded[1::4]<<2)|(padded[2::4]<<4)|(padded[3::4]<<6)).astype(np.uint8)
 rp.write_bytes(z.tobytes());out=(ip,pp,sp,rp,mp);size=56693376+sum(p.stat().st_size for p in out);assert size==a["projected_tensor_bytes"]
 receipt=d/f"{mode}-pack.json";D.write_json(receipt,dict(status="GROUP_PACKED",mode=mode,selection_sha256=pin,projected_tensor_bytes=size,files={p.name:D.file_sha(p) for p in out},matrices=rec))
 print("GROUP_PACKED",mode,size,D.file_sha(receipt),flush=True)
def assign(root,mode,mods,sel,pin):
 d=work(root);r=read(d/f"{mode}-pack.json");assert r["status"]=="GROUP_PACKED" and r["selection_sha256"]==pin
 a=sel["arms"][mode]
 for f,h in r["files"].items():assert D.file_sha(d/f)==h
 mask=np.unpackbits(np.frombuffer((d/f"{mode}.map").read_bytes(),np.uint8),bitorder="little").astype(bool);assert len(mask)==N and mask.sum()==a["groups"]
 z=np.frombuffer((d/f"{mode}.ratios").read_bytes(),np.uint8);ri=np.stack((z&3,(z>>2)&3,(z>>4)&3,(z>>6)&3),axis=1).reshape(-1);assert not ri[a["groups"]:].any();ri=ri[:a["groups"]]
 _,_,rs=source(root);lookup=dict(mods);offset=j=0
 with torch.no_grad(),(d/f"{mode}.int4").open("rb") as i,(d/f"{mode}.pentary").open("rb") as p,(d/f"{mode}.scales").open("rb") as s:
  for v,rec in zip(rs,r["matrices"]):
   n=v["name"];g=v["groups"];m=mask[offset:offset+g];offset+=g;k=int(m.sum());assert rec["name"]==n and rec["groups"]==g and rec["pentary_groups"]==k
   ib=A.check_file(i,rec["int4_offset"],rec["int4_bytes"],rec["int4_sha256"]);pb=A.check_file(p,rec["pentary_offset"],rec["pentary_bytes"],rec["pentary_sha256"]);sb=A.check_file(s,rec["scale_offset"],rec["scale_bytes"],rec["scale_sha256"])
   raw=np.frombuffer(ib,np.uint8).reshape(-1,32);q=np.stack((raw&15,raw>>4),axis=2).reshape(-1,64).astype(np.int8)-8
   w=np.empty((g,64),np.float32);w[~m]=q
   if k:
    q=T.P.decode(pb).astype(np.int8)-2;rr=RATIOS[ri[j:j+k]].reshape(-1,1);j+=k;w[m]=np.where(np.abs(q)==2,np.sign(q)*rr,q)
   sc=np.frombuffer(sb,"<f2").astype(np.float32).reshape(-1,1);assert np.isfinite(sc).all() and (sc>0).all()
   lookup[n].weight.copy_(torch.from_numpy(w*sc).reshape_as(lookup[n].weight))
  assert offset==N and j==a["groups"] and not i.read(1) and not p.read(1) and not s.read(1)
 return r["projected_tensor_bytes"]
def ids(n):
 ex=set(np.linspace(0,n-1,64,dtype=np.int64));p=[]
 for i in range(64):
  j=(2*i+1)*n//128
  while j in ex or j in p:j+=1
  p.append(j)
 ex|=set(p)
 for _ in range(7):
  pool=[j for j in range(n) if j not in ex];ex|={pool[(2*i+1)*len(pool)//256] for i in range(128)}
 assert len(ex)==1024
 pool=[j for j in range(n) if j not in ex];return [pool[(2*i+1)*len(pool)//256] for i in range(128)]
def evaluate(root,mode,pin):
 d=work(root);p=d/"selection.json";assert D.file_sha(p)==pin;sel=read(p);assert sel["status"]=="GROUP_SELECTION_FROZEN" and mode in MODES
 tok,model,mods=C.load(root)
 if mode=="reference":size=sum(v.numel() for v in model.parameters())*2
 elif mode=="prior-int4":size=F.decode_model(root,mods,"int4",16)
 elif mode in ("int4-96","mixed-96"):
  _,parent,_=source(root);size=J.load_final(root,mode[:-3],mods,parent)
 else:size=assign(root,mode,mods,sel,pin)
 p=d/"calibration.json";assert D.file_sha(p)==sel["calibration_sha256"];cal=read(p);p=d/"blocks.npy";assert D.file_sha(p)==cal["blocks_sha256"]
 b=np.load(p,allow_pickle=False);confirmation=M.M.tune_score(model,b[16:20])+M.M.tune_score(model,b[20:24]);assert sum(x["count"] for x in confirmation)==1016
 E.ids=ids;data,th=E.samples(tok,root);rows=[];t0=time.monotonic()
 with torch.inference_mode():
  for base in range(0,len(data),4):
   group=data[base:base+4];n=max(len(v) for _,v in group);x=torch.zeros((len(group),n),dtype=torch.long);mask=torch.zeros_like(x)
   for j,(_,v) in enumerate(group):x[j,:len(v)]=torch.tensor(v);mask[j,:len(v)]=1
   logits=model(input_ids=x,attention_mask=mask,use_cache=False).logits
   for j,(doc,v) in enumerate(group):
    l=logits[j,:len(v)-1];y=x[j,1:len(v)];loss=torch.nn.functional.cross_entropy(l,y,reduction="none")
    assert torch.isfinite(loss).all();rows.append(dict(document=doc,count=len(v)-1,nll=float(loss.double().sum()),top1=int((l.argmax(-1)==y).sum())))
 n=sum(v["count"] for v in rows);rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss;assert rss<3600000
 rp=d/f"eval-{mode}.json";assert not rp.exists();D.write_json(rp,dict(status="GROUP_EVAL_PASS",mode=mode,selection_sha256=pin,eval_token_sha256=th,projected_tensor_bytes=size,tokens=n,perplexity=math.exp(sum(v["nll"] for v in rows)/n),top1=sum(v["top1"] for v in rows)/n,confirmation=confirmation,rows=rows,seconds=time.monotonic()-t0,peak_rss_kib=rss));print("GROUP_EVAL_PASS",mode,n,size,math.exp(sum(v["nll"] for v in rows)/n),flush=True)
if __name__=="__main__":
 C.configure();root=Path(sys.argv[1]).resolve();a=sys.argv[2]
 if a=="collect":collect(root)
 elif a=="fit":fit(root,int(sys.argv[3]),sys.argv[4])
 elif a=="freeze":freeze(root,sys.argv[3])
 elif a=="pack":pack(root,sys.argv[3],sys.argv[4])
 elif a=="eval":evaluate(root,sys.argv[3],sys.argv[4])
 else:raise ValueError(a)
