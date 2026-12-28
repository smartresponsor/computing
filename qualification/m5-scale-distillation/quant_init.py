"""Exact previously qualified calibration quantizer; returns codes/scales too."""
import hashlib
import numpy as np
import torch
G=64
FACTORS=(1.0,.875,.75,.625,.5,.375,.25)
sha=lambda b:hashlib.sha256(b).hexdigest()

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
        refined_groups=int(win.sum()),zeros=int((q==0).sum()),clamped=clamped),qbest.to(torch.int8).reshape_as(w),sbest.clone()
