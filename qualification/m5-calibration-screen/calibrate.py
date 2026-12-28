"""CPU-only matched calibration; no training, remote code or GPU."""
import hashlib
import json
import math
from pathlib import Path
import resource
import sys
import time
import numpy as np
import pyarrow.parquet as pq
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

G=64
FACTORS=(1.0,.875,.75,.625,.5,.375,.25)
SPEC={"ternary":(-1,1,5),"pentary":(-2,2,3),"int4":(-8,7,2)}
sha=lambda b: hashlib.sha256(b).hexdigest()

def configure():
    assert torch.version.cuda is None
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    torch.manual_seed(0)
    torch.use_deterministic_algorithms(True)

def load(root):
    tok=AutoTokenizer.from_pretrained(root/"model",local_files_only=True,trust_remote_code=False)
    model=AutoModelForCausalLM.from_pretrained(root/"model",torch_dtype=torch.float32,local_files_only=True,
        trust_remote_code=False,use_safetensors=True,attn_implementation="eager").eval()
    assert all(p.device.type=="cpu" and p.dtype==torch.float32 for p in model.parameters())
    eligible=[(n,m) for n,m in model.named_modules() if n.startswith("model.layers.") and isinstance(m,torch.nn.Linear)]
    assert len(eligible)==210
    return tok,model,eligible

def train_blocks(tok,p):
    rows=pq.read_table(p,columns=["text"])["text"].to_pylist()
    starts=np.linspace(0,len(rows)-64,8,dtype=np.int64).tolist()
    assert all(b-a>=64 for a,b in zip(starts,starts[1:]))
    blocks=[]
    for i in starts:
        ids=tok("\n".join(rows[i:i+64]),add_special_tokens=False,verbose=False)["input_ids"]
        assert len(ids)>=128
        blocks.append(ids[:128])
    return np.array(blocks,dtype="<i8"),starts

def val_blocks(tok,p):
    rows=pq.read_table(p,columns=["text"])["text"].to_pylist()
    ids=tok("\n".join(rows),add_special_tokens=False,verbose=False)["input_ids"]
    starts=np.linspace(0,len(ids)-256,8,dtype=np.int64).tolist()
    assert all(b-a>=256 for a,b in zip(starts,starts[1:]))
    return np.array([ids[i:i+256] for i in starts],dtype="<i8"),starts

def collect(root):
    d=root/"calibration-v1"
    tok,model,mods=load(root)
    blocks,starts=train_blocks(tok,d/"train.parquet")
    sums={};counts={};handles=[]
    def hook(name):
        def fn(module,inp):
            x=inp[0].detach().double().reshape(-1,module.in_features)
            assert torch.isfinite(x).all()
            v=x.square().sum(0)
            sums[name]=sums.get(name,torch.zeros_like(v))+v
            counts[name]=counts.get(name,0)+len(x)
        return fn
    for name,m in mods: handles.append(m.register_forward_pre_hook(hook(name)))
    with torch.inference_mode():
        for i,b in enumerate(blocks):
            model(input_ids=torch.from_numpy(b.copy()).view(1,-1),use_cache=False)
            print("CALIBRATION_WINDOW",i,flush=True)
    for h in handles:h.remove()
    assert len(counts)==210 and set(counts.values())=={1024}
    data={n:(sums[n]/counts[n]).numpy() for n,_ in mods}
    p=d/"teacher-moments.npz";assert not p.exists()
    np.savez(p,**data)
    record=dict(status="CALIBRATION_MOMENTS_FROZEN",tokens_per_matrix=1024,matrices=210,
                train_block_sha256=sha(blocks.tobytes()),train_row_starts=starts,
                moment_sha256=sha(p.read_bytes()),array_sha256={n:sha(v.astype("<f8").tobytes()) for n,v in data.items()})
    (d/"moments-receipt.json").write_text(json.dumps(record,sort_keys=True,indent=2)+"\n")
    print(json.dumps({k:v for k,v in record.items() if k!="array_sha256"}))

def quant(w,spec,moment):
    lo,hi,digits=spec; base=hi-lo+1
    assert w.dtype==torch.float32 and w.ndim==2 and w.shape[-1]%G==0
    f=w.reshape(w.shape[0],-1,G).double();assert torch.isfinite(f).all()
    a=torch.from_numpy(moment.copy()).reshape(1,-1,G).double()
    assert torch.isfinite(a).all() and (a>=0).all()
    a=a/a.mean()+1e-6 if a.mean()>0 else torch.ones_like(a)
    # Unweighted input (ones) normalizes to a constant: same optimum.
    span=torch.maximum(f.amax(-1,keepdim=True)/hi,-f.amin(-1,keepdim=True)/(-lo))
    nonzero=span>0
    best=torch.full_like(span,float("inf"));qbest=torch.zeros_like(f);sbest=torch.ones_like(span)
    def codes(s):
        v=f/s
        return v.sign()*torch.floor(v.abs()+.5)
    for factor in FACTORS:
        s=torch.where(nonzero,span*factor,1.)
        q=codes(s).clamp(lo,hi)
        err=((f-q*s).square()*a).sum(-1,keepdim=True)
        win=err<best
        best=torch.where(win,err,best);qbest=torch.where(win,q,qbest);sbest=torch.where(win,s,sbest)
    num=(f*qbest*a).sum(-1,keepdim=True); den=(qbest.square()*a).sum(-1,keepdim=True)
    ss=torch.where((den>0)&(num>0),num/den.clamp_min(1e-300),sbest)
    ss=torch.where(nonzero,torch.minimum(torch.maximum(ss,span*.125),span),1.)
    qq=codes(ss).clamp(lo,hi)
    err=((f-qq*ss).square()*a).sum(-1,keepdim=True)
    win=err<best
    best=torch.where(win,err,best);qbest=torch.where(win,qq,qbest);sbest=torch.where(win,ss,sbest)
    clamped=int(((codes(sbest)<lo)|(codes(sbest)>hi)).sum())
    q=qbest.numpy().astype(np.int8).reshape(-1,G)
    assert q.min()>=lo and q.max()<=hi
    pad=(-G)%digits
    cv=np.pad(q-lo,((0,0),(0,pad)),constant_values=-lo)
    packed=(cv.reshape(len(q),-1,digits).astype(np.uint16)*np.array([base**j for j in range(digits)],dtype=np.uint16)).sum(2).astype(np.uint8)
    u=np.stack([(packed//base**j)%base for j in range(digits)],2).reshape(len(q),-1).astype(np.int16)+lo
    assert np.array_equal(u[:,:G],q) and np.all(u[:,G:]==0)
    assert np.all(packed.astype(np.uint16)<base**digits)
    recon=qbest*sbest
    return recon.float().reshape_as(w),dict(elements=q.size,groups=len(q),packed_bytes=packed.nbytes,
        scale_bytes=sbest.numel()*8,packed_sha256=sha(packed.tobytes()),scale_sha256=sha(sbest.numpy().astype("<f8").tobytes()),
        sse=float((f-recon).square().sum()),energy=float(f.square().sum()),objective_sse=float(best.sum()),
        refined_groups=int(win.sum()),zeros=int((q==0).sum()),clamped=clamped)

def run(root,mode):
    d=root/"calibration-v1"
    tok,model,mods=load(root)
    blocks,starts=val_blocks(tok,d/"validation.parquet")
    stats=[];t0=time.monotonic()
    mompath=d/"teacher-moments.npz"
    mreceipt=json.loads((d/"moments-receipt.json").read_bytes())
    assert mreceipt["moment_sha256"]==sha(mompath.read_bytes())
    if mode!="reference":
        name,kind=mode.rsplit("-",1)
        with np.load(mompath,allow_pickle=False) as ms,torch.no_grad():
            assert set(ms.files)=={n for n,_ in mods}
            for n,m in mods:
                v=ms[n]
                assert sha(v.astype("<f8").tobytes())==mreceipt["array_sha256"][n]
                if kind=="unweighted": v=np.ones_like(v)
                out,r=quant(m.weight.detach(),SPEC[name],v)
                m.weight.copy_(out);r["name"]=n;stats.append(r)
    prep=time.monotonic()-t0
    rows=[]
    with torch.inference_mode():
        for i,b in enumerate(blocks):
            inp=torch.from_numpy(b.copy()).view(1,-1);t=time.monotonic()
            logits=model(input_ids=inp,use_cache=False).logits[0,:-1];y=inp[0,1:]
            losses=torch.nn.functional.cross_entropy(logits,y,reduction="none")
            assert torch.isfinite(losses).all()
            rows.append(dict(index=i,start=starts[i],count=255,nll=float(losses.double().sum()),
                             top1=int((logits.argmax(-1)==y).sum()),elapsed_s=time.monotonic()-t))
            print(mode,i,rows[-1]["nll"],flush=True)
    count=sum(r["count"] for r in rows);nll=sum(r["nll"] for r in rows)/count
    total=sum(p.numel() for p in model.parameters());eligible=sum(m.weight.numel() for _,m in mods)
    record=dict(mode=mode,torch=torch.__version__,threads=4,token_sha256=sha(blocks.tobytes()),moment_sha256=mreceipt["moment_sha256"],
                tokens=count,perplexity=math.exp(nll),mean_nll=nll,top1=sum(r["top1"] for r in rows)/count,
                total_parameters=total,eligible_parameters=eligible,unchanged_parameters=total-eligible,
                prepare_seconds=prep,dense_eval_seconds=sum(r["elapsed_s"] for r in rows),
                peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,rows=rows,matrix_stats=stats)
    p=d/(mode+".json");assert not p.exists();p.write_text(json.dumps(record,sort_keys=True,indent=2)+"\n")
    print("CALIBRATION_ARM_COMPLETE",mode,record["perplexity"],record["top1"],sha(p.read_bytes()))

def selftest():
    w=torch.zeros((2,G),dtype=torch.float32);w[1,:5]=torch.tensor([-2.,-1.,0.,1.,2.])
    for name,spec in SPEC.items():
        out,m=quant(w,spec,np.ones(G));assert not out[0].any()
        assert m["groups"]==2 and m["scale_bytes"]==16 and m["packed_bytes"]==2*math.ceil(G/spec[-1])
        assert torch.equal(out,quant(w,spec,np.ones(G))[0])
    print("CALIBRATION_QUANTIZER_FIXTURES_PASS")

if __name__=="__main__":
    configure()
    if sys.argv[1:]==["--self-test"]: selftest()
    else:
        assert len(sys.argv)==3
        root=Path(sys.argv[1]).resolve();mode=sys.argv[2]
        if mode=="collect":collect(root)
        else:
            assert mode=="reference" or mode in {f"{n}-{k}" for n in SPEC for k in ("unweighted","weighted")}
            run(root,mode)
