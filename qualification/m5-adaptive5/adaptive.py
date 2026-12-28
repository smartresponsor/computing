"""Activation-weighted symmetric nonuniform five-level PTQ, frozen matrices, CPU."""
import hashlib,importlib.util,json,math,sys,resource,time
from pathlib import Path
from contextlib import ExitStack
import numpy as np
import torch
from safetensors import safe_open
HERE=Path(__file__).resolve().parent
def local(p,n):
    s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
M=local(HERE.parent/"m5-matrix-allocation/matrix.py","matrix")
P=local(HERE.parent/"m5-pentary19/pack.py","pack19")
F=M.F;C=M.C;D=M.D;sha=C.sha;G=64
assert D.file_sha(HERE.parent/"m5-matrix-allocation/matrix.py")=="5e5e020fc5ce04022cf5fec21eeea3c2c26b0835c2f440c15597c909dbf1934b"
assert D.file_sha(HERE.parent/"m5-pentary19/pack.py")=="1b57151de0bb396746e2634b805d27340d10c89d92a9dcca55d2aa881e02dbd8"
MOM="48902dfb3da0c3d61662a08218b7c6728b414eefcf7c5eac2f02d42cac55c48f"
MOMREC="f59d5a45f617f4e37bca75ec6da60b569a0d2b7925a9a8ce9dd448fc3774e572"
RATIOS=(1.25,1.5,2.,2.5,3.,4.)
FACTORS=(1.,.75,.5,.375)
ARMS=("fixed","adaptive","int4")
BATCHES=tuple(range(0,210,30))
def work(root):return root/"adaptive5-v1"
def read(p):return json.loads(p.read_bytes())
def scales16(s):
    # All scales finite positive after rounding; minimum positive binary16 handles tiny groups.
    return s.clamp(min=2.**-24,max=65504).half().double()
def vals(q,r):
    if r is None:return q.double()
    return torch.where(q.abs()==2,q.sign().double()*r,q.double())
def codes(f,s,r):
    v=f/s
    if r is None:return (v.sign()*torch.floor(v.abs()+.5)).clamp(-8,7).to(torch.int8)
    a=v.abs();idx=(a>=.5).to(torch.int8)+(a>=(1+r)/2).to(torch.int8)
    return (idx*v.sign().to(torch.int8)).to(torch.int8)
def objective(f,q,s,r,w):return ((f-vals(q,r)*s).square()*w).sum(-1,keepdim=True)
def fit_one(f,w,r):
    if r is None:span=torch.maximum(f.amax(-1,keepdim=True)/7,-f.amin(-1,keepdim=True)/8)
    else:span=f.abs().amax(-1,keepdim=True)/r
    nz=span>0
    qbest=torch.zeros_like(f,dtype=torch.int8);sbest=torch.ones_like(span);best=torch.full_like(span,float("inf"))
    for fac in FACTORS:
        s=scales16(torch.where(nz,span*fac,1.))
        q=codes(f,s,r);e=objective(f,q,s,r,w);win=e<best
        best=torch.where(win,e,best);qbest=torch.where(win,q,qbest);sbest=torch.where(win,s,sbest)
    v=vals(qbest,r);num=(f*v*w).sum(-1,keepdim=True);den=(v.square()*w).sum(-1,keepdim=True)
    ss=torch.where((den>0)&(num>0),num/den.clamp_min(1e-300),sbest)
    ss=scales16(torch.where(nz,torch.minimum(torch.maximum(ss,span*.125),span),1.))
    q=codes(f,ss,r);err=objective(f,q,ss,r,w);win=err<best
    qbest=torch.where(win,q,qbest);sbest=torch.where(win,ss,sbest);best=torch.where(win,err,best)
    assert torch.isfinite(best).all() and torch.isfinite(sbest).all() and (sbest>0).all()
    assert torch.equal(sbest,sbest.half().double())
    return qbest,sbest,float(best.sum())
def pack(q,arm):
    ar=q.numpy().reshape(-1,G)
    if arm=="int4":
        x=(ar.astype(np.int16)+8).astype(np.uint8);assert x.max()<=15
        b=(x[:,::2]|(x[:,1::2]<<4)).tobytes()
        z=np.frombuffer(b,dtype=np.uint8).reshape(-1,32)
        d=np.stack((z&15,z>>4),axis=2).reshape(-1,G).astype(np.int16)-8
        assert np.array_equal(d,ar);return b
    x=(ar.astype(np.int16)+2).astype(np.uint8);assert x.max()<=4
    b=P.encode(x);assert np.array_equal(P.decode(b),x);return b
def selftest():
    z=torch.zeros((1,2,G),dtype=torch.float64);z[0,1,:5]=torch.tensor([-2.,-1.,0.,1.,2.])
    w=torch.ones((1,2,G),dtype=torch.float64)
    for a,r in (("fixed",2.),("adaptive",1.25),("int4",None)):
        q,s,e=fit_one(z,w,r)
        assert q[0,0].abs().sum()==0 and s[0,0]==1 and e>=0
        b=pack(q,a);assert len(b)==2*(32 if a=="int4" else 19)
    print("ADAPTIVE_FIXTURES_PASS")
def names(root):
    r=read(F.work(root)/"audit-pentary.json")
    assert r["status"]=="PACKED_FP16_PAYLOAD_VERIFIED"
    return sorted(v["name"] for v in r["matrices"])
def fit(root,start):
    assert start in BATCHES;d=work(root);t=time.monotonic()
    mp=root/"calibration-v1/teacher-moments.npz";mr=root/"calibration-v1/moments-receipt.json"
    assert D.file_sha(mp)==MOM and D.file_sha(mr)==MOMREC
    mrec=read(mr);assert mrec["moment_sha256"]==MOM
    model=root/"model/model.safetensors";assert D.file_sha(model)==F.MODEL
    nn=names(root);selected=nn[start:start+30];out={a:[] for a in ARMS};counts={}
    with ExitStack() as stack,torch.inference_mode():
        ms=stack.enter_context(np.load(mp,allow_pickle=False));sf=stack.enter_context(safe_open(str(model),framework="pt",device="cpu"))
        assert set(ms.files)==set(nn)
        files={}
        for a in ARMS:
            files[a]=[stack.enter_context((d/f"{a}-{start:03}.{ext}").open("xb")) for ext in ("codes","scales")]
            if a=="adaptive":files[a].append(stack.enter_context((d/f"{a}-{start:03}.ratios").open("xb")))
        for n in selected:
            source=sf.get_tensor(n+".weight");assert source.dtype==torch.bfloat16
            f=source.double().reshape(source.shape[0],-1,G)
            m=ms[n];assert sha(m.astype("<f8").tobytes())==mrec["array_sha256"][n]
            w=torch.from_numpy(m.copy()).reshape(1,-1,G).double()
            assert torch.isfinite(w).all() and (w>=0).all()
            w=w/w.mean()+1e-6 if w.mean()>0 else torch.ones_like(w)
            assert torch.isfinite(f).all()
            trial=[];best=None;fixed=None
            for r in RATIOS:
                q,s,e=fit_one(f,w,r);trial.append(dict(ratio=r,objective=e))
                if r==2.:fixed=(q,s,e,r)
                if best is None or e<best[2]:best=(q,s,e,r)
            assert fixed is not None and best is not None and best[2]<=fixed[2]
            iq,isc,ie=fit_one(f,w,None)
            for arm,(q,s,e,r) in zip(ARMS,(fixed,best,(iq,isc,ie,None))):
                actual=objective(f,q,s,r,w);assert math.isclose(float(actual.sum()),e,abs_tol=1e-12,rel_tol=1e-12)
                cb=pack(q,arm);sb=s.numpy().astype("<f2").tobytes()
                cg,sg,*rg=files[arm];row=dict(name=n,shape=list(source.shape),groups=s.numel(),elements=q.numel(),
                  code_offset=cg.tell(),code_bytes=len(cb),code_sha256=sha(cb),scale_offset=sg.tell(),scale_bytes=len(sb),scale_sha256=sha(sb),
                  ratio=r,weighted_sse=e,weighted_energy=float((f.square()*w).sum()),sse=float((f-vals(q,r)*s).square().sum()),energy=float(f.square().sum()))
                if arm=="adaptive":
                    assert r in RATIOS;rb=np.array([r],dtype="<f2").tobytes()
                    row.update(ratio_offset=rg[0].tell(),ratio_bytes=2,ratio_sha256=sha(rb),trials=trial);rg[0].write(rb)
                    counts[str(r)]=counts.get(str(r),0)+1
                cg.write(cb);sg.write(sb);out[arm].append(row)
            print("MATRIX_FIT",n,"adaptive_ratio",best[3],flush=True)
    stream_hash={}
    for a in ARMS:
        stream_hash[a]={ext:D.file_sha(d/f"{a}-{start:03}.{ext}") for ext in ("codes","scales")+(("ratios",) if a=="adaptive" else ())}
        assert len(out[a])==30
    r=dict(status="ADAPTIVE_FIT_BATCH_PASS",start=start,source_model_sha256=F.MODEL,moments_sha256=MOM,
        arm_stats=out,stream_sha256=stream_hash,ratio_counts=counts,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,seconds=time.monotonic()-t)
    assert r["peak_rss_kib"]<3600000
    D.write_json(d/f"fit-{start:03}.json",r);print("ADAPTIVE_FIT_BATCH_PASS",start,counts,flush=True)
def check_file(f,offset,size,digest):
    f.seek(offset);v=f.read(size)
    assert len(v)==size and sha(v)==digest
    return v
def freeze(root):
    d=work(root);ss=[read(d/f"fit-{n:03}.json") for n in BATCHES];nn=names(root)
    arms={};hist={};total={}
    for a in ARMS:
        count=0;rows=[];weighted=energy=0.;size=56693376
        for n,b in zip(BATCHES,ss):
            assert b["status"]=="ADAPTIVE_FIT_BATCH_PASS" and b["start"]==n and b["source_model_sha256"]==F.MODEL and b["moments_sha256"]==MOM
            ext=("codes","scales")+(("ratios",) if a=="adaptive" else ())
            with ExitStack() as es:
                fs={}
                for e in ext:
                    p=d/f"{a}-{n:03}.{e}";assert D.file_sha(p)==b["stream_sha256"][a][e];fs[e]=es.enter_context(p.open("rb"))
                for v in b["arm_stats"][a]:
                    assert v["name"]==nn[count] and v["elements"]==v["groups"]*G;count+=1
                    for e,key in [("codes","code"),("scales","scale")]+([("ratios","ratio")] if a=="adaptive" else []):
                        f=fs[e];assert f.tell()==v[key+"_offset"]
                        check_file(f,v[key+"_offset"],v[key+"_bytes"],v[key+"_sha256"])
                    size+=v["code_bytes"]+v["scale_bytes"]+v.get("ratio_bytes",0)
                    rows.append(dict(batch=n,**v));weighted+=v["weighted_sse"];energy+=v["weighted_energy"]
                for f in fs.values():assert not f.read(1)
        assert count==210 and sum(x["groups"] for x in rows)==1658880
        arms[a]=dict(projected_tensor_bytes=size,weighted_sse=weighted,weighted_energy=energy,matrices=rows)
    fixed={v["name"]:v for v in arms["fixed"]["matrices"]}
    for v in arms["adaptive"]["matrices"]:
        assert v["ratio_sha256"]==sha(np.array([v["ratio"]],dtype="<f2").tobytes())
        assert v["weighted_sse"]<=fixed[v["name"]]["weighted_sse"] and v["weighted_sse"]==min(x["objective"] for x in v["trials"])
        hist[str(v["ratio"])]=hist.get(str(v["ratio"]),0)+1
    assert arms["fixed"]["projected_tensor_bytes"]==91529856 and arms["adaptive"]["projected_tensor_bytes"]==91530276 and arms["int4"]["projected_tensor_bytes"]==113095296
    r=dict(status="ADAPTIVE_CODEBOOKS_FROZEN_BEFORE_EVAL",source_model_sha256=F.MODEL,moments_sha256=MOM,ratio_counts=hist,arms=arms,
      fit_receipt_sha256=[D.file_sha(d/f"fit-{n:03}.json") for n in BATCHES])
    p=d/"selection.json";D.write_json(p,r)
    print("ADAPTIVE_FROZEN",D.file_sha(p),json.dumps(hist),json.dumps({a:v["weighted_sse"] for a,v in arms.items()}),flush=True)
def fresh_ids(n):
    old=set(np.linspace(0,n-1,64,dtype=np.int64).tolist());prior=[]
    for i in range(64):
        j=(2*i+1)*n//128
        while j in old or j in prior:j+=1
        prior.append(j)
    excluded=old|set(prior)|set(M.final_indices(n))
    assert len(excluded)==256
    eligible=[i for i in range(n) if i not in excluded]
    out=[eligible[(2*i+1)*len(eligible)//256] for i in range(128)]
    assert len(set(out))==128 and not excluded.intersection(out)
    return out
def samples(tok,root):
    p=root/"mixed-v1/lambada_test_en.jsonl";assert D.file_sha(p)==F.CORPUS
    docs=[json.loads(l)["text"] for l in p.read_text(encoding="utf8").splitlines()];assert len(docs)==5153
    data=[]
    for i in fresh_ids(len(docs)):
        ids=tok(docs[i],add_special_tokens=False,verbose=False)["input_ids"];assert 2<=len(ids)<=512
        data.append((i,ids))
    return data,sha(json.dumps([dict(i=i,ids=v) for i,v in data],separators=(",",":"),sort_keys=True).encode())
def decode(root,mods,a,frozen):
    d=work(root);row={v["name"]:v for v in frozen["arms"][a]["matrices"]}
    assert set(row)=={n for n,_ in mods}
    with torch.no_grad():
        for n,m in mods:
            r=row[n];batch=r["batch"];rr=r["ratio"]
            with (d/f"{a}-{batch:03}.codes").open("rb") as f:cb=check_file(f,r["code_offset"],r["code_bytes"],r["code_sha256"])
            with (d/f"{a}-{batch:03}.scales").open("rb") as f:sb=check_file(f,r["scale_offset"],r["scale_bytes"],r["scale_sha256"])
            if a=="adaptive":
                with (d/f"{a}-{batch:03}.ratios").open("rb") as f:rb=check_file(f,r["ratio_offset"],2,r["ratio_sha256"])
                assert float(np.frombuffer(rb,dtype="<f2")[0])==rr
            if a=="int4":
                z=np.frombuffer(cb,dtype=np.uint8).reshape(-1,32)
                ar=np.stack((z&15,z>>4),axis=2).reshape(-1,G).astype(np.int8)-8
            else:ar=P.decode(cb).astype(np.int8)-2
            q=torch.from_numpy(ar.copy());s=torch.from_numpy(np.frombuffer(sb,dtype="<f2").copy()).double().reshape(-1,1)
            assert torch.isfinite(s).all() and (s>0).all() and q.numel()==m.weight.numel()
            m.weight.copy_((vals(q,rr)*s).float().reshape_as(m.weight))
    return frozen["arms"][a]["projected_tensor_bytes"]
def evaluate(root,mode,expected):
    d=work(root);t=time.monotonic();f=d/"selection.json";assert D.file_sha(f)==expected
    frozen=read(f);assert frozen["status"]=="ADAPTIVE_CODEBOOKS_FROZEN_BEFORE_EVAL"
    assert D.file_sha(root/"model/model.safetensors")==F.MODEL
    tok,model,mods=C.load(root)
    if mode=="reference":nbytes=sum(p.numel() for p in model.parameters())*2
    elif mode in ARMS:nbytes=decode(root,mods,mode,frozen)
    elif mode in ("qat-int4","qat-pentary"):
        a=mode[4:];nbytes=F.decode_model(root,mods,a,16)
        if a=="pentary":nbytes-=4976640 # previously exact verified dense19 representation
    else:raise ValueError(mode)
    data,th=samples(tok,root);rows=[]
    with torch.inference_mode():
        for base in range(0,len(data),4):
            group=data[base:base+4];n=max(len(v) for _,v in group)
            ids=torch.zeros((len(group),n),dtype=torch.long);mask=torch.zeros_like(ids)
            for j,(_,v) in enumerate(group):ids[j,:len(v)]=torch.tensor(v);mask[j,:len(v)]=1
            logits=model(input_ids=ids,attention_mask=mask,use_cache=False).logits
            for j,(doc,v) in enumerate(group):
                x=logits[j,:len(v)-1];y=ids[j,1:len(v)]
                loss=torch.nn.functional.cross_entropy(x,y,reduction="none");assert torch.isfinite(loss).all()
                rows.append(dict(document=doc,count=len(v)-1,nll=float(loss.double().sum()),top1=int((x.argmax(-1)==y).sum())))
    n=sum(v["count"] for v in rows);r=dict(status="ADAPTIVE_EVAL_PASS",mode=mode,selection_sha256=expected,eval_token_sha256=th,tokens=n,
        projected_tensor_bytes=nbytes,perplexity=math.exp(sum(v["nll"] for v in rows)/n),top1=sum(v["top1"] for v in rows)/n,
        rows=rows,seconds=time.monotonic()-t,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    assert r["peak_rss_kib"]<3600000
    D.write_json(d/f"eval-{mode}.json",r);print("ADAPTIVE_EVAL_PASS",mode,r["perplexity"],r["top1"],nbytes,n,flush=True)
if __name__=="__main__":
    C.configure()
    if sys.argv[1:]==["--self-test"]:selftest()
    else:
        root=Path(sys.argv[1]).resolve();mode=sys.argv[2]
        if mode.startswith("fit-"):assert len(sys.argv)==3;fit(root,int(mode[4:]))
        elif mode=="freeze":assert len(sys.argv)==3;freeze(root)
        elif mode.startswith("eval-"):assert len(sys.argv)==4;evaluate(root,mode[5:],sys.argv[3])
        else:raise ValueError(mode)

