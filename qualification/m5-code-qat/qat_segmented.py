"""Deterministic four-step checkpoints for recomputed CPU QAT."""
import importlib.util
import json
import math
from pathlib import Path
import resource
import sys
import time
import numpy as np
import torch
from safetensors.torch import load_file, save_file

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("recomputed",HERE/"qat_recomputed.py")
V=importlib.util.module_from_spec(spec);spec.loader.exec_module(V)
Q=V.Q;D=Q.D;C=Q.C
assert D.file_sha(HERE/"qat_recomputed.py")=="c5919a9b5c4c32bb963726d1315900a68ecc4de061fe222544bac7a19c4253dc"
Q.rootdir=lambda root:root/"qat-v3"
Q.QATLinear=V.BoundedQATLinear
SEG=4

def export_state(params,opt):
    out={}
    for name,p in params:
        s=opt.state[p]
        assert set(s)=={"step","exp_avg","exp_avg_sq"}
        out[name+".param"]=p.detach().clone()
        for k in s:out[name+"."+k]=s[k].detach().clone()
    return out

def restore_state(params,opt,tensors,at):
    expected={n+"."+k for n,_ in params for k in ("param","step","exp_avg","exp_avg_sq")}
    assert set(tensors)==expected
    with torch.no_grad():
        for n,p in params:
            v=tensors[n+".param"]
            assert v.shape==p.shape and v.dtype==p.dtype and torch.isfinite(v).all()
            p.copy_(v)
            s={k:tensors[n+"."+k].clone() for k in ("step","exp_avg","exp_avg_sq")}
            assert s["step"].numel()==1 and int(s["step"].item())==at
            assert all(s[k].shape==p.shape and s[k].dtype==p.dtype and torch.isfinite(s[k]).all() for k in ("exp_avg","exp_avg_sq"))
            opt.state[p]=s

def make_model(root,alpha):
    _,model,mods=C.load(root);torch.manual_seed(Q.SEED)
    for p in model.parameters():p.requires_grad_(False)
    init=root/"distill-v1"/(alpha+"-init.safetensors")
    ir=json.loads((root/"distill-v1"/(alpha+"-init.json")).read_bytes())
    assert D.file_sha(init)==ir["sha256"]
    inp=load_file(str(init),device="cpu");new=[]
    for name,m in mods:
        assert m.bias is None
        mod=Q.QATLinear(m.weight.detach(),inp[name+".q"],inp[name+".s"],C.SPEC[alpha])
        parent,attr=name.rsplit(".",1);setattr(model.get_submodule(parent),attr,mod);new.append((name,mod))
    del mods
    lrpas=[p for _,m in new for p in (m.a,m.b)];lp=[m.logmul for _,m in new]
    params=[(n,p) for n,p in model.named_parameters() if p.requires_grad]
    assert sum(p.numel() for p in lp)==1658880
    assert sum(p.numel() for _,p in params)==sum(p.numel() for p in lrpas+lp)
    opt=torch.optim.AdamW([dict(params=lrpas,lr=.01),dict(params=lp,lr=.005)],betas=(.9,.999),eps=1e-8,weight_decay=0.)
    return model,new,inp,init,ir,lrpas,lp,params,opt

def train_segment(root,alpha,start):
    assert alpha in Q.ALPH and start in range(0,Q.STEPS,SEG)
    d=Q.rootdir(root);t0=time.monotonic()
    assert not (d/(alpha+"-train.json")).exists()
    tr=json.loads((d/"teacher-receipt.json").read_bytes());p=d/"train-blocks.npy"
    assert D.file_sha(p)==tr["blocks_sha256"] and tr["steps"]==24 and tr["targets"]==1536
    teacherpin=D.file_sha(d/"teacher-receipt.json")
    blocks=np.load(p,allow_pickle=False)
    assert blocks.shape==(24,65)
    model,new,inp,init,ir,lrpas,lp,params,opt=make_model(root,alpha)
    history=[];segments=[];previous=None
    if start:
        # Validate the complete preceding checkpoint chain.
        for end in range(SEG,start+1,SEG):
            c=d/f"{alpha}-checkpoint-{end:02}.safetensors";rpath=d/f"{alpha}-segment-{end:02}.json"
            r=json.loads(rpath.read_bytes())
            assert r["start"]==end-SEG and r["end"]==end and r["init_sha256"]==ir["sha256"] and r["teacher_receipt_sha256"]==teacherpin
            assert r["prior_segment_sha256"]==previous and r["checkpoint_sha256"]==D.file_sha(c)
            assert [x["step"] for x in r["steps"]]==list(range(end-SEG,end))
            history.extend(r["steps"]);segments.append(dict(end=end,receipt_sha256=D.file_sha(rpath),wall_seconds=r["wall_seconds"],peak_rss_kib=r["peak_rss_kib"]))
            previous=D.file_sha(rpath)
        restore_state(params,opt,load_file(str(c),device="cpu"),start)
    else:
        assert not any(d.glob(alpha+"-segment-*.json"))
    steps=[]
    for i in range(start,start+SEG):
        b=blocks[i];pf=d/f"teacher-{i:02}.npy";assert D.file_sha(pf)==tr["teacher_logprob_sha256"][i]
        teacher=torch.from_numpy(np.load(pf,allow_pickle=False));x=torch.from_numpy(b.copy()).view(1,-1)
        opt.zero_grad(set_to_none=True);t=time.monotonic()
        logits=model(input_ids=x,use_cache=False).logits[0,:-1];logp=torch.log_softmax(logits.float(),-1)
        kl=torch.nn.functional.kl_div(logp,teacher,reduction="batchmean",log_target=True)
        ce=torch.nn.functional.nll_loss(logp,x[0,1:]);loss=.75*kl+.25*ce
        assert torch.isfinite(loss);loss.backward()
        gn=torch.nn.utils.clip_grad_norm_([p for _,p in params],1.,error_if_nonfinite=True)
        opt.step()
        with torch.no_grad():
            for pp in lp:pp.clamp_(-.5,.5)
        rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        row=dict(step=i,loss=float(loss.detach()),kl=float(kl.detach()),ce=float(ce.detach()),grad_norm=float(gn),seconds=time.monotonic()-t,rss_kib=rss)
        steps.append(row)
        print(alpha,"QAT_SEGMENT_STEP",i,row["loss"],"rss",rss,flush=True)
        assert rss<3600000
    end=start+SEG
    c=d/f"{alpha}-checkpoint-{end:02}.safetensors";rpath=d/f"{alpha}-segment-{end:02}.json"
    assert not c.exists() and not rpath.exists()
    save_file(export_state(params,opt),str(c))
    r=dict(start=start,end=end,steps=steps,init_sha256=ir["sha256"],teacher_receipt_sha256=teacherpin,prior_segment_sha256=previous,
           checkpoint_sha256=D.file_sha(c),wall_seconds=time.monotonic()-t0,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    assert r["peak_rss_kib"]<3600000
    D.write_json(rpath,r)
    print("QAT_SEGMENT_COMPLETE",alpha,start,end,r["checkpoint_sha256"],flush=True)
    if end!=Q.STEPS:return
    history+=steps;segments.append(dict(end=end,receipt_sha256=D.file_sha(rpath),wall_seconds=r["wall_seconds"],peak_rss_kib=r["peak_rss_kib"]))
    assert [s["step"] for s in history]==list(range(24))
    out={};stats=[]
    with torch.no_grad():
        for name,m in new:
            q,s=m.export();assert torch.isfinite(s).all() and (s>0).all()
            row=Q.packing(q,C.SPEC[alpha]);row.update(name=name,elements=q.numel(),groups=s.numel(),
              changed_codes=int((q!=inp[name+".q"]).sum()),initial_threshold_corrections=m.corrections,
              scale_sha256=Q.sha(s.numpy().astype("<f8").tobytes()),max_abs_log=float(m.logmul.abs().max()))
            out[name+".q"]=q;out[name+".s"]=s;stats.append(row)
    assert sum(r["elements"] for r in stats)==106168320 and sum(r["changed_codes"] for r in stats)>0
    p=d/(alpha+"-qat.safetensors");assert not p.exists();save_file(out,str(p))
    assert D.file_sha(init)==ir["sha256"]
    rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    assert rss<3600000
    D.write_json(d/(alpha+"-train.json"),dict(status="CODE_QAT_24_STEPS_COMPLETE_SEGMENTED",alphabet=alpha,init_sha256=ir["sha256"],
        final_sha256=D.file_sha(p),teacher_receipt_sha256=teacherpin,learned_low_rank_parameters=sum(p.numel() for p in lrpas),
        learned_scale_parameters=sum(p.numel() for p in lp),steps=history,matrices=stats,segments=segments,
        wall_seconds=sum(s["wall_seconds"] for s in segments[:-1])+time.monotonic()-t0,peak_rss_kib=max(rss,*(s["peak_rss_kib"] for s in segments))))
    print("QAT_COMPLETE",alpha,sum(r["changed_codes"] for r in stats),D.file_sha(p),flush=True)

def selftest():
    C.configure();torch.manual_seed(0)
    p=torch.nn.Parameter(torch.randn(4,3));q=torch.nn.Parameter(torch.randn(4,3))
    x=torch.randn(4,3)
    def opt():
        return torch.optim.AdamW([p,q],lr=.005,weight_decay=0.)
    def step(o):
        o.zero_grad();loss=(p*q-x).square().mean();loss.backward();o.step()
    o=opt()
    for i in range(4):step(o)
    state=export_state([("p",p),("q",q)],o)
    for i in range(4):step(o)
    expected=(p.detach().clone(),q.detach().clone(),export_state([("p",p),("q",q)],o))
    o2=opt();restore_state([("p",p),("q",q)],o2,state,4)
    for i in range(4):step(o2)
    assert torch.equal(p,expected[0]) and torch.equal(q,expected[1])
    assert all(torch.equal(v,expected[2][k]) for k,v in export_state([("p",p),("q",q)],o2).items())
    print("SEGMENT_RESUME_ADAMW_EXACT_PASS_NO_MODEL_TRAINING")

if __name__=="__main__":
    if sys.argv[1:]==["--self-test"]:selftest()
    else:
        Q.C.configure()
        assert len(sys.argv)==3
        root=Path(sys.argv[1]).resolve();mode=sys.argv[2]
        if mode.startswith("train-"):
            _,alpha,start=mode.split("-");train_segment(root,alpha,int(start))
        elif mode.startswith("eval-"):Q.evaluate(root,mode[5:])
        else:raise ValueError("mode")
