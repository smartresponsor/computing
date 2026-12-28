"""Memory-bounded recomputed STE backward. No trained model runs by default."""
import importlib.util
import json
import math
from pathlib import Path
import resource
import sys
import torch

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("qat_original",HERE/"qat.py")
Q=importlib.util.module_from_spec(spec);spec.loader.exec_module(Q)
assert Q.D.file_sha(HERE/"qat.py")=="2bc938756ee3c9bf7741c6d90f0918ff305666524966b3ef3a712661fc088c74"
G=64

class RecomputedLinear(torch.autograd.Function):
    @staticmethod
    def forward(ctx,x,latent,scale0,a,b,logmul,lo,hi):
        rows,cols=latent.shape
        u=(latent+b@a).reshape(rows,-1,G)
        q=Q.discrete(u,lo,hi)
        scale=scale0*logmul.exp().double()
        weight=(q.double()*scale).float().reshape(rows,cols)
        ctx.save_for_backward(x,latent,scale0,a,b,logmul)
        ctx.lo,ctx.hi=lo,hi
        return torch.nn.functional.linear(x,weight)

    @staticmethod
    def backward(ctx,grad_output):
        # Recompute exactly one layer. No saved dense weights, q, or surrogate.
        x,latent,scale0,a,b,logmul=ctx.saved_tensors
        rows,cols=latent.shape
        u=(latent+b@a).reshape(rows,-1,G)
        q=Q.discrete(u,ctx.lo,ctx.hi)
        mult=logmul.exp()
        scale=scale0*mult.double()
        weight=(q.double()*scale).float().reshape(rows,cols)
        gout=grad_output.reshape(-1,rows)
        xx=x.reshape(-1,cols)
        gx=(gout@weight).reshape_as(x) if ctx.needs_input_grad[0] else None
        gw=(gout.T@xx).reshape_as(u)
        # Same surrogate derivatives as qat.py; clamp uses inclusive boundary.
        gu=(gw*scale.float()*((u>=ctx.lo-.5)&(u<=ctx.hi+.5))).reshape(rows,cols)
        ga=b.T@gu
        gb=gu@a.T
        gs=(gw*q.float()).sum(-1,keepdim=True)
        gl=(gs.double()*scale0).float()*mult
        return gx,None,None,ga,gb,gl,None,None

class BoundedQATLinear(Q.QATLinear):
    def forward(self,x):
        return RecomputedLinear.apply(x,self.latent,self.scale0,self.a,self.b,self.logmul,self.lo,self.hi)

def test():
    Q.C.configure();torch.manual_seed(20261228)
    for alpha,spec in Q.C.SPEC.items():
        w=torch.linspace(-1,1,128*4).view(8,64)
        dec,stats,q,s=Q.D.Q.quant(w,spec,torch.ones(64).numpy())
        a=Q.QATLinear(w,q,s,spec);b=BoundedQATLinear(w,q,s,spec)
        with torch.no_grad():
            a.b.uniform_(-.5,.5);a.logmul.uniform_(-.2,.2)
            b.a.copy_(a.a);b.b.copy_(a.b);b.logmul.copy_(a.logmul)
        x=torch.randn(3,5,64,requires_grad=True);y=x.detach().clone().requires_grad_()
        out=a(x);out2=b(y)
        assert torch.equal(out,out2),alpha
        grad=torch.randn_like(out)
        out.backward(grad);out2.backward(grad)
        for name,ref,val in (("input",x.grad,y.grad),("A",a.a.grad,b.a.grad),("B",a.b.grad,b.b.grad),("scale",a.logmul.grad,b.logmul.grad)):
            torch.testing.assert_close(ref,val,rtol=2e-5,atol=2e-6,msg=alpha+" "+name)
        with torch.no_grad():
            qa,sa=a.export();qb,sb=b.export()
            assert torch.equal(qa,qb) and torch.equal(sa,sb)
        print("RECOMPUTED_STE_EXACT_FORWARD_AND_GRADIENT_PASS",alpha)
    print("QAT_V2_OFFLINE_PASS_NO_MODEL_TRAINING")

def main():
    if sys.argv[1:]==["--self-test"]:test();return
    # An explicit future owner-approved experiment must bind a new directory.
    raise SystemExit("HOLD_OWNER_GO: use preregistered V2 campaign entry after owner decision")
if __name__=="__main__":main()
