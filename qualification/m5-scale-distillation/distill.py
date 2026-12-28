"""Fixed-code scale adaptation with full-vocabulary teacher distillation."""
import hashlib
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
from safetensors.torch import load_file, save_file

HERE=Path(__file__).resolve().parent
def import_exact(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    return mod

C=import_exact(HERE.parent/"m5-calibration-screen/calibrate.py","calibrate")
Q=import_exact(HERE/"quant_init.py","quant_init")
assert C.sha((HERE.parent/"m5-calibration-screen/calibrate.py").read_bytes())=="d5c5fafc8dd8082b2f27f9006193762f13ccce3d3ee6c8be0c18e0ca11742c67"
G=64
N=16
ALPH=tuple(C.SPEC)
sha=C.sha
def file_sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def write_json(path,x):
    assert not path.exists()
    path.write_text(json.dumps(x,sort_keys=True,indent=2)+"\n")

def rootdir(root): return root/"distill-v1"

def train_blocks(tok,root):
    rows=pq.read_table(root/"calibration-v1/train.parquet",columns=["text"])["text"].to_pylist()
    starts=np.linspace(0,len(rows)-64,33,dtype=np.int64).tolist()[1::2]
    old=json.loads((root/"calibration-v1/moments-receipt.json").read_bytes())["train_row_starts"]
    assert len(starts)==N and all(abs(a-b)>=64 for a in starts for b in old)
    assert all(b-a>=64 for a,b in zip(starts,starts[1:]))
    blocks=[]
    for i in starts:
        ids=tok("\n".join(rows[i:i+64]),add_special_tokens=False,verbose=False)["input_ids"]
        assert len(ids)>=65;blocks.append(ids[:65])
    return np.array(blocks,dtype="<i8"),starts

def eval_blocks(tok,root):
    rows=pq.read_table(root/"data/test-00000-of-00001.parquet",columns=["text"])["text"].to_pylist()
    ids=tok("\n".join(rows),add_special_tokens=False,verbose=False)["input_ids"]
    old=np.linspace(0,len(ids)-256,16,dtype=np.int64).tolist()
    actual=json.loads((root/"reference.json").read_bytes())
    assert old==[r["start"] for r in actual["rows"]]
    starts=[(old[i]+old[i+1])//2 for i in range(0,15,2)]
    assert len(starts)==8 and all(abs(a-b)>=256 for a in starts for b in old)
    assert all(b-a>=256 for a,b in zip(starts,starts[1:]))
    return np.array([ids[i:i+256] for i in starts],dtype="<i8"),starts

def teacher(root):
    d=rootdir(root);tok,model,mods=C.load(root)
    blocks,starts=train_blocks(tok,root);p=d/"train-blocks.npy";assert not p.exists()
    np.save(p,blocks,allow_pickle=False)
    hashes=[]
    with torch.inference_mode():
        for i,b in enumerate(blocks):
            t=model(input_ids=torch.from_numpy(b.copy()).view(1,-1),use_cache=False).logits[0,:-1]
            lp=torch.log_softmax(t.float(),dim=-1).contiguous()
            assert torch.isfinite(lp).all() and lp.shape==(64,49152)
            f=d/f"teacher-{i:02}.npy";assert not f.exists();np.save(f,lp.numpy(),allow_pickle=False)
            hashes.append(file_sha(f));print("TEACHER_STEP",i,flush=True)
    write_json(d/"teacher-receipt.json",dict(status="TEACHER_TARGETS_FROZEN",train_row_starts=starts,blocks_sha256=file_sha(p),teacher_logprob_sha256=hashes,steps=N,targets=1024))
    print("TEACHER_TARGETS_FROZEN")

def prepare(root,alphabet):
    d=rootdir(root);_,model,mods=C.load(root)
    mompath=root/"calibration-v1/teacher-moments.npz"
    mr=json.loads((root/"calibration-v1/moments-receipt.json").read_bytes())
    assert file_sha(mompath)==mr["moment_sha256"]
    prior=json.loads((root/"calibration-v1"/(alphabet+"-weighted.json")).read_bytes())
    ps={x["name"]:x for x in prior["matrix_stats"]};tensors={}
    with np.load(mompath,allow_pickle=False) as ms,torch.no_grad():
        for name,m in mods:
            moment=ms[name];assert sha(moment.astype("<f8").tobytes())==mr["array_sha256"][name]
            recon,stats,q,s=Q.quant(m.weight.detach(),C.SPEC[alphabet],moment)
            assert all(stats[k]==ps[name][k] for k in ("packed_sha256","scale_sha256","packed_bytes","scale_bytes","elements","groups"))
            assert torch.equal(recon,(q.reshape(q.shape[0],-1,G).double()*s).float().reshape_as(q))
            tensors[name+".q"]=q.contiguous();tensors[name+".s"]=s.contiguous()
    p=d/(alphabet+"-init.safetensors");assert not p.exists();save_file(tensors,str(p))
    write_json(d/(alphabet+"-init.json"),dict(status="EXACT_CALIBRATED_INITIALIZATION",matrices=210,
        elements=sum(v.numel() for k,v in tensors.items() if k.endswith(".q")),
        scales=sum(v.numel() for k,v in tensors.items() if k.endswith(".s")),sha256=file_sha(p),
        prior_receipt_sha256=file_sha(root/"calibration-v1"/(alphabet+"-weighted.json"))))
    print("INIT_EXACT_PASS",alphabet,file_sha(p))

class ScaledLinear(torch.nn.Module):
    def __init__(self,q,s):
        super().__init__()
        assert q.ndim==2 and s.shape==(q.shape[0],q.shape[1]//G,1)
        self.register_buffer("base",(q.reshape(q.shape[0],-1,G).double()*s).float())
        self.log_multiplier=torch.nn.Parameter(torch.zeros(s.shape,dtype=torch.float32))
    def forward(self,x):
        w=(self.base*self.log_multiplier.exp()).reshape(self.base.shape[0],-1)
        return torch.nn.functional.linear(x,w)

def train(root,alphabet):
    d=rootdir(root);t0=time.monotonic();_,model,mods=C.load(root)
    for p in model.parameters():p.requires_grad_(False)
    init=d/(alphabet+"-init.safetensors");ir=json.loads((d/(alphabet+"-init.json")).read_bytes())
    assert file_sha(init)==ir["sha256"] and ir["scales"]==1658880
    inp=load_file(str(init),device="cpu");new=[]
    for name,m in mods:
        assert m.bias is None
        q,s=inp[name+".q"],inp[name+".s"]
        mod=ScaledLinear(q,s)
        parent,attr=name.rsplit(".",1)
        setattr(model.get_submodule(parent),attr,mod);new.append((name,mod))
    del mods
    params=[m.log_multiplier for _,m in new]
    assert sum(p.numel() for p in params)==1658880
    assert sum(p.numel() for p in model.parameters() if p.requires_grad)==1658880
    optimizer=torch.optim.AdamW(params,lr=.02,betas=(.9,.999),eps=1e-8,weight_decay=0.)
    tr=json.loads((d/"teacher-receipt.json").read_bytes());p=d/"train-blocks.npy"
    assert file_sha(p)==tr["blocks_sha256"];blocks=np.load(p,allow_pickle=False)
    steps=[]
    for i,b in enumerate(blocks):
        pf=d/f"teacher-{i:02}.npy";assert file_sha(pf)==tr["teacher_logprob_sha256"][i]
        teacher=torch.from_numpy(np.load(pf,allow_pickle=False))
        x=torch.from_numpy(b.copy()).view(1,-1)
        optimizer.zero_grad(set_to_none=True)
        t=time.monotonic();logits=model(input_ids=x,use_cache=False).logits[0,:-1]
        logp=torch.log_softmax(logits.float(),dim=-1)
        kl=torch.nn.functional.kl_div(logp,teacher,reduction="batchmean",log_target=True)
        ce=torch.nn.functional.nll_loss(logp,x[0,1:])
        loss=.75*kl+.25*ce
        assert torch.isfinite(loss)
        loss.backward()
        gn=torch.nn.utils.clip_grad_norm_(params,1.0,error_if_nonfinite=True)
        optimizer.step()
        with torch.no_grad():
            for pp in params:pp.clamp_(-.5,.5)
        row=dict(step=i,loss=float(loss.detach()),kl=float(kl.detach()),ce=float(ce.detach()),grad_norm=float(gn),seconds=time.monotonic()-t)
        steps.append(row)
        print(alphabet,"STEP",i,row["loss"],"grad",row["grad_norm"],"rss",resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,flush=True)
        assert resource.getrusage(resource.RUSAGE_SELF).ru_maxrss<3_600_000
    assert len(steps)==N
    effective={};stats=[]
    with torch.no_grad():
        for name,mod in new:
            base=inp[name+".s"];q=inp[name+".q"]
            log=mod.log_multiplier.detach()
            assert torch.isfinite(log).all()
            s=(base*log.exp().double()).contiguous()
            zero=(q.reshape(q.shape[0],-1,G)==0).all(dim=-1,keepdim=True)
            s=torch.where(zero,torch.ones_like(s),s)
            assert torch.isfinite(s).all() and (s>0).all()
            effective[name+".s"]=s
            stats.append(dict(name=name,groups=s.numel(),scale_sha256=sha(s.numpy().astype("<f8").tobytes()),
                              max_abs_log=float(log.abs().max()),mean_abs_log=float(log.abs().mean()),changed=int((s!=base).sum())))
    assert file_sha(init)==ir["sha256"]
    p=d/(alphabet+"-adapted.safetensors");assert not p.exists();save_file(effective,str(p))
    write_json(d/(alphabet+"-train.json"),dict(status="SCALE_DISTILLATION_16_STEPS_COMPLETE",alphabet=alphabet,
        init_sha256=ir["sha256"],adapted_sha256=file_sha(p),teacher_receipt_sha256=file_sha(d/"teacher-receipt.json"),
        learned_parameters=1658880,steps=steps,scales=stats,wall_seconds=time.monotonic()-t0,
        peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
    print("DISTILLATION_COMPLETE",alphabet,file_sha(p))

def evaluate(root,mode):
    d=rootdir(root);tok,model,mods=C.load(root)
    # All training must have completed and been frozen before final windows.
    assert all((d/(a+"-train.json")).exists() for a in ALPH)
    blocks,starts=eval_blocks(tok,root)
    if mode!="reference":
        a,variant=mode.rsplit("-",1)
        init=d/(a+"-init.safetensors");ir=json.loads((d/(a+"-init.json")).read_bytes());assert file_sha(init)==ir["sha256"]
        inp=load_file(str(init),device="cpu")
        scales=inp
        if variant=="adapted":
            p=d/(a+"-adapted.safetensors");r=json.loads((d/(a+"-train.json")).read_bytes());assert file_sha(p)==r["adapted_sha256"]
            scales=load_file(str(p),device="cpu")
            assert len(scales)==210
        with torch.no_grad():
            for name,m in mods:
                q,s=inp[name+".q"],scales[name+".s"]
                assert q.min()>=C.SPEC[a][0] and q.max()<=C.SPEC[a][1] and torch.isfinite(s).all() and (s>0).all()
                m.weight.copy_((q.reshape(q.shape[0],-1,G).double()*s).float().reshape_as(q))
        del inp,scales
    rows=[]
    with torch.inference_mode():
        for i,b in enumerate(blocks):
            x=torch.from_numpy(b.copy()).view(1,-1);t=time.monotonic()
            logits=model(input_ids=x,use_cache=False).logits[0,:-1]
            target=x[0,1:];loss=torch.nn.functional.cross_entropy(logits,target,reduction="none")
            assert torch.isfinite(loss).all()
            rows.append(dict(index=i,start=starts[i],count=255,nll=float(loss.double().sum()),top1=int((logits.argmax(-1)==target).sum()),seconds=time.monotonic()-t))
    total=sum(r["count"] for r in rows);ppl=math.exp(sum(r["nll"] for r in rows)/total);top1=sum(r["top1"] for r in rows)/total
    write_json(d/("eval-"+mode+".json"),dict(mode=mode,eval_block_sha256=sha(blocks.tobytes()),tokens=total,rows=rows,perplexity=ppl,top1=top1))
    print("FINAL_EVAL_COMPLETE",mode,ppl,top1)
if __name__=="__main__":
    C.configure()
    assert len(sys.argv)==3
    root=Path(sys.argv[1]).resolve();mode=sys.argv[2]
    if mode=="teacher":teacher(root)
    elif mode.startswith("prepare-"):prepare(root,mode[8:])
    elif mode.startswith("train-"):train(root,mode[6:])
    elif mode.startswith("eval-"):evaluate(root,mode[5:])
    else:raise ValueError("mode")
