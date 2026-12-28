"""CPU-only low-rank code-changing QAT, no residuals after export."""
import importlib.util
import json
import math
from pathlib import Path
import resource
import sys
import time
import numpy as np
import pyarrow.parquet as pq
import torch
from safetensors.torch import load_file,save_file

HERE=Path(__file__).resolve().parent
def import_local(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
D=import_local(HERE.parent/"m5-scale-distillation/distill.py","distill")
C=D.C
assert D.file_sha(HERE.parent/"m5-scale-distillation/distill.py")=="c63d65f5761fe3beb899a86f9253b6cb201390fc136bdabf83bcea9560c4c9dc"
G=64
RANK=8
STEPS=24
SEED=20261228
ALPH=tuple(C.SPEC)
sha=C.sha
def rootdir(root):return root/"qat-v1"

def training_blocks(tok,root):
    rows=pq.read_table(root/"calibration-v1/train.parquet",columns=["text"])["text"].to_pylist()
    prior=json.loads((root/"calibration-v1/moments-receipt.json").read_bytes())["train_row_starts"]
    prior+=json.loads((root/"distill-v1/teacher-receipt.json").read_bytes())["train_row_starts"]
    candidates=np.linspace(0,len(rows)-64,101,dtype=np.int64).tolist()
    ok=[i for i in candidates if all(abs(i-j)>=64 for j in prior)]
    assert len(ok)>=STEPS
    starts=[ok[i] for i in np.linspace(0,len(ok)-1,STEPS,dtype=np.int64)]
    assert len(set(starts))==STEPS and all(b-a>=64 for a,b in zip(starts,starts[1:]))
    blocks=[]
    for i in starts:
        ids=tok("\n".join(rows[i:i+64]),add_special_tokens=False,verbose=False)["input_ids"]
        assert len(ids)>=65;blocks.append(ids[:65])
    return np.array(blocks,dtype="<i8"),starts

def final_blocks(tok,root):
    p=rootdir(root)/"TinyStories-valid.txt";pin=json.loads((rootdir(root)/"eval-pins.json").read_bytes())
    assert D.file_sha(p)==pin["sha256"] and p.stat().st_size==pin["size"]
    stories=p.read_text(encoding="utf8").split("<|endoftext|>")
    starts=np.linspace(0,len(stories)-8,8,dtype=np.int64).tolist()
    assert all(b-a>=8 for a,b in zip(starts,starts[1:]))
    blocks=[]
    for i in starts:
        ids=tok("<|endoftext|>".join(stories[i:i+8]),add_special_tokens=False,verbose=False)["input_ids"]
        assert len(ids)>=256;blocks.append(ids[:256])
    return np.array(blocks,dtype="<i8"),starts

def teacher(root):
    d=rootdir(root);tok,model,_=C.load(root)
    blocks,starts=training_blocks(tok,root);p=d/"train-blocks.npy";assert not p.exists()
    np.save(p,blocks,allow_pickle=False);hashes=[]
    with torch.inference_mode():
        for i,b in enumerate(blocks):
            lp=torch.log_softmax(model(input_ids=torch.from_numpy(b.copy()).view(1,-1),use_cache=False).logits[0,:-1].float(),-1).contiguous()
            assert lp.shape==(64,49152) and torch.isfinite(lp).all()
            f=d/f"teacher-{i:02}.npy";assert not f.exists();np.save(f,lp.numpy(),allow_pickle=False)
            hashes.append(D.file_sha(f))
    D.write_json(d/"teacher-receipt.json",dict(status="QAT_TEACHER_TARGETS_FROZEN",train_row_starts=starts,blocks_sha256=D.file_sha(p),
        teacher_logprob_sha256=hashes,steps=STEPS,targets=STEPS*64))
    print("QAT_TEACHER_TARGETS_FROZEN",STEPS*64)

def discrete(u,lo,hi):
    x=u.double()
    return (x.sign()*torch.floor(x.abs()+.5)).clamp(lo,hi).to(torch.int8)

def normalized_base(w,s,q,lo,hi):
    u=(w.reshape(w.shape[0],-1,G).double()/s).float()
    want=q.reshape_as(u)
    bad=discrete(u,lo,hi)!=want
    correction=int(bad.sum())
    if correction:u=torch.where(bad,torch.nextafter(u,want.float()),u)
    assert torch.equal(discrete(u,lo,hi),want)
    return u.reshape_as(w),correction

class QATLinear(torch.nn.Module):
    def __init__(self,w,q,s,spec):
        super().__init__()
        self.lo,self.hi,_=spec;self.rows,self.cols=w.shape
        u,self.corrections=normalized_base(w,s,q,self.lo,self.hi)
        self.register_buffer("latent",u.contiguous())
        self.register_buffer("scale0",s.contiguous())
        self.a=torch.nn.Parameter(torch.empty((RANK,self.cols),dtype=torch.float32))
        torch.nn.init.uniform_(self.a,-1/math.sqrt(self.cols),1/math.sqrt(self.cols))
        self.b=torch.nn.Parameter(torch.zeros((self.rows,RANK),dtype=torch.float32))
        self.logmul=torch.nn.Parameter(torch.zeros_like(s,dtype=torch.float32))
    def levels(self):
        u=(self.latent+self.b@self.a).reshape(self.rows,-1,G)
        with torch.no_grad():q=discrete(u.detach(),self.lo,self.hi)
        scale=self.scale0*self.logmul.exp().double()
        return u,q,scale
    def forward(self,x):
        u,q,scale=self.levels()
        cl=u.clamp(self.lo-.5,self.hi+.5)
        qste=q.float()+(cl-cl.detach())
        proxy=qste*scale.float()
        with torch.no_grad():exact=(q.double()*scale.detach()).float()
        w=(exact+(proxy-proxy.detach())).reshape(self.rows,self.cols)
        return torch.nn.functional.linear(x,w)
    def export(self):
        _,q,s=self.levels()
        zero=(q==0).all(-1,keepdim=True)
        s=torch.where(zero,torch.ones_like(s),s)
        return q.reshape(self.rows,self.cols).contiguous(),s.contiguous()

def packing(q,spec):
    lo,hi,digits=spec;base=hi-lo+1
    arr=q.numpy().reshape(-1,G);assert arr.min()>=lo and arr.max()<=hi
    cv=np.pad(arr-lo,((0,0),(0,(-G)%digits)),constant_values=-lo)
    pack=(cv.reshape(len(cv),-1,digits).astype(np.uint16)*np.array([base**j for j in range(digits)],dtype=np.uint16)).sum(2).astype(np.uint8)
    u=np.stack([(pack//base**j)%base for j in range(digits)],2).reshape(len(cv),-1).astype(np.int16)+lo
    assert np.array_equal(u[:,:G],arr) and np.all(u[:,G:]==0) and np.all(pack.astype(np.uint16)<base**digits)
    return dict(packed_sha256=sha(pack.tobytes()),packed_bytes=pack.nbytes)

def train(root,alpha):
    t0=time.monotonic();d=rootdir(root);_,model,mods=C.load(root)
    torch.manual_seed(SEED)
    for p in model.parameters():p.requires_grad_(False)
    init=root/"distill-v1"/(alpha+"-init.safetensors");ir=json.loads((root/"distill-v1"/(alpha+"-init.json")).read_bytes())
    assert D.file_sha(init)==ir["sha256"]
    inp=load_file(str(init),device="cpu");new=[]
    for name,m in mods:
        assert m.bias is None
        mod=QATLinear(m.weight.detach(),inp[name+".q"],inp[name+".s"],C.SPEC[alpha])
        parent,attr=name.rsplit(".",1);setattr(model.get_submodule(parent),attr,mod);new.append((name,mod))
    del mods
    lrpas=[p for _,m in new for p in (m.a,m.b)];lp=[m.logmul for _,m in new];params=lrpas+lp
    assert sum(p.numel() for p in lp)==1658880
    assert sum(p.numel() for p in model.parameters() if p.requires_grad)==sum(p.numel() for p in params)
    optimizer=torch.optim.AdamW([dict(params=lrpas,lr=.01),dict(params=lp,lr=.005)],betas=(.9,.999),eps=1e-8,weight_decay=0.)
    tr=json.loads((d/"teacher-receipt.json").read_bytes());p=d/"train-blocks.npy"
    assert D.file_sha(p)==tr["blocks_sha256"];blocks=np.load(p,allow_pickle=False)
    steps=[]
    for i,b in enumerate(blocks):
        pf=d/f"teacher-{i:02}.npy";assert D.file_sha(pf)==tr["teacher_logprob_sha256"][i]
        teacher=torch.from_numpy(np.load(pf,allow_pickle=False));x=torch.from_numpy(b.copy()).view(1,-1)
        optimizer.zero_grad(set_to_none=True);t=time.monotonic()
        logits=model(input_ids=x,use_cache=False).logits[0,:-1];logp=torch.log_softmax(logits.float(),-1)
        kl=torch.nn.functional.kl_div(logp,teacher,reduction="batchmean",log_target=True)
        ce=torch.nn.functional.nll_loss(logp,x[0,1:]);loss=.75*kl+.25*ce
        assert torch.isfinite(loss);loss.backward()
        gn=torch.nn.utils.clip_grad_norm_(params,1.,error_if_nonfinite=True)
        optimizer.step()
        with torch.no_grad():
            for pp in lp:pp.clamp_(-.5,.5)
        row=dict(step=i,loss=float(loss.detach()),kl=float(kl.detach()),ce=float(ce.detach()),grad_norm=float(gn),seconds=time.monotonic()-t)
        steps.append(row);rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        print(alpha,"QAT_STEP",i,row["loss"],"rss",rss,flush=True)
        assert rss<3600000
    assert len(steps)==STEPS
    out={};stats=[]
    with torch.no_grad():
        for name,m in new:
            q,s=m.export();assert torch.isfinite(s).all() and (s>0).all()
            r=packing(q,C.SPEC[alpha]);r.update(name=name,elements=q.numel(),groups=s.numel(),
                changed_codes=int((q!=inp[name+".q"]).sum()),initial_threshold_corrections=m.corrections,
                scale_sha256=sha(s.numpy().astype("<f8").tobytes()),max_abs_log=float(m.logmul.abs().max()))
            out[name+".q"]=q;out[name+".s"]=s;stats.append(r)
    assert sum(r["elements"] for r in stats)==106168320
    assert sum(r["changed_codes"] for r in stats)>0
    p=d/(alpha+"-qat.safetensors");assert not p.exists();save_file(out,str(p))
    assert D.file_sha(init)==ir["sha256"]
    D.write_json(d/(alpha+"-train.json"),dict(status="CODE_QAT_24_STEPS_COMPLETE",alphabet=alpha,init_sha256=ir["sha256"],
        final_sha256=D.file_sha(p),teacher_receipt_sha256=D.file_sha(d/"teacher-receipt.json"),
        learned_low_rank_parameters=sum(p.numel() for p in lrpas),learned_scale_parameters=sum(p.numel() for p in lp),
        steps=steps,matrices=stats,wall_seconds=time.monotonic()-t0,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
    print("QAT_COMPLETE",alpha,sum(r["changed_codes"] for r in stats),D.file_sha(p))

def evaluate(root,mode):
    d=rootdir(root);tok,model,mods=C.load(root)
    assert all((d/(a+"-train.json")).exists() for a in ALPH)
    blocks,starts=final_blocks(tok,root)
    if mode!="reference":
        alpha,variant=mode.rsplit("-",1)
        if variant=="qat":
            p=d/(alpha+"-qat.safetensors");r=json.loads((d/(alpha+"-train.json")).read_bytes());assert D.file_sha(p)==r["final_sha256"]
            inp=load_file(str(p),device="cpu");scales=inp
        else:
            p=root/"distill-v1"/(alpha+"-init.safetensors");r=json.loads((root/"distill-v1"/(alpha+"-init.json")).read_bytes());assert D.file_sha(p)==r["sha256"]
            inp=load_file(str(p),device="cpu");scales=inp
            if variant=="scaleonly":
                p2=root/"distill-v1"/(alpha+"-adapted.safetensors");tr=json.loads((root/"distill-v1"/(alpha+"-train.json")).read_bytes());assert D.file_sha(p2)==tr["adapted_sha256"]
                scales=load_file(str(p2),device="cpu")
        with torch.no_grad():
            for name,m in mods:
                q,s=inp[name+".q"],scales[name+".s"]
                assert q.min()>=C.SPEC[alpha][0] and q.max()<=C.SPEC[alpha][1] and torch.isfinite(s).all() and (s>0).all()
                m.weight.copy_((q.reshape(q.shape[0],-1,G).double()*s).float().reshape_as(q))
        del inp,scales
    rows=[]
    with torch.inference_mode():
        for i,b in enumerate(blocks):
            x=torch.from_numpy(b.copy()).view(1,-1);t=time.monotonic()
            logits=model(input_ids=x,use_cache=False).logits[0,:-1]
            y=x[0,1:];loss=torch.nn.functional.cross_entropy(logits,y,reduction="none")
            assert torch.isfinite(loss).all()
            rows.append(dict(index=i,start=starts[i],count=255,nll=float(loss.double().sum()),top1=int((logits.argmax(-1)==y).sum()),seconds=time.monotonic()-t))
    total=sum(r["count"] for r in rows);ppl=math.exp(sum(r["nll"] for r in rows)/total);top1=sum(r["top1"] for r in rows)/total
    D.write_json(d/("eval-"+mode+".json"),dict(mode=mode,eval_block_sha256=sha(blocks.tobytes()),tokens=total,rows=rows,perplexity=ppl,top1=top1))
    print("QAT_FINAL_EVAL_COMPLETE",mode,ppl,top1)

def selftest():
    for alpha,spec in C.SPEC.items():
        w=torch.linspace(-1,1,128).view(2,64)
        dec,stats,q,s=D.Q.quant(w,spec,np.ones(64))
        m=QATLinear(w,q,s,spec);x=torch.ones((2,64));assert torch.equal(m(x),torch.nn.functional.linear(x,dec))
        m(x).square().sum().backward()
        assert m.b.grad is not None and torch.isfinite(m.b.grad).all() and m.b.grad.abs().sum()>0
        with torch.no_grad():m.b.fill_(10.)
        z,t=m.export();assert (z!=q).any();packing(z,spec)
    print("CODE_CHANGING_STE_FIXTURES_PASS")

if __name__=="__main__":
    C.configure()
    if sys.argv[1:]==["--self-test"]:selftest()
    else:
        assert len(sys.argv)==3
        root=Path(sys.argv[1]).resolve();mode=sys.argv[2]
        if mode=="teacher":teacher(root)
        elif mode.startswith("train-"):train(root,mode[6:])
        elif mode.startswith("eval-"):evaluate(root,mode[5:])
        else:raise ValueError("mode")
