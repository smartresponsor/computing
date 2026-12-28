"""Memory-recomputed matched adaptive-codebook QAT, four-step checkpoints."""
import importlib.util,json,math,resource,sys,time
from pathlib import Path
import numpy as np
import torch
from safetensors.torch import load_file,save_file
HERE=Path(__file__).resolve().parent
def local(p,n):
    t=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(t);t.loader.exec_module(m);return m
A=local(HERE.parent/"m5-adaptive5/adaptive.py","adapt")
S=local(HERE.parent/"m5-code-qat/qat_segmented.py","seg")
C=A.C;D=A.D;F=A.F;P=A.P;sha=C.sha
assert D.file_sha(HERE.parent/"m5-adaptive5/adaptive.py")=="b7d6ac7bf9ae820a2887aad58a8a008679b2419e0e825852a4b3f06676d77a6a"
assert D.file_sha(HERE.parent/"m5-code-qat/qat_segmented.py")=="e1e4d9d361f9c2576411faa01052ad12bacf5e9cafb2c4e31b47aca0e9879847"
ARMS=("fixed","adaptive","int4");G=64;RANK=8;SEED=20261228;STEPS=24;SEG=4
SEL="b720246b0b90b9cb50e87518b495280b1ef0cee4e531e87a2cd7b453e7236621"
TEACHER="e92042bc84b289c889f375e2f7b5f78ec4acb53fa536aa28cce3f9a59c540727"
def work(root):return root/"adaptive-qat-v1"
def read(p):return json.loads(p.read_bytes())
def initial(root,arm,row):
    d=A.work(root);n=row["batch"];r=row["ratio"]
    with (d/f"{arm}-{n:03}.codes").open("rb") as f:cb=A.check_file(f,row["code_offset"],row["code_bytes"],row["code_sha256"])
    with (d/f"{arm}-{n:03}.scales").open("rb") as f:sb=A.check_file(f,row["scale_offset"],row["scale_bytes"],row["scale_sha256"])
    if arm=="adaptive":
        with (d/f"{arm}-{n:03}.ratios").open("rb") as f:rb=A.check_file(f,row["ratio_offset"],2,row["ratio_sha256"])
        assert float(np.frombuffer(rb,dtype="<f2")[0])==r
    if arm=="int4":
        z=np.frombuffer(cb,dtype=np.uint8).reshape(-1,32)
        ar=np.stack((z&15,z>>4),axis=2).reshape(-1,G).astype(np.int8)-8
    else:ar=P.decode(cb).astype(np.int8)-2
    q=torch.from_numpy(ar.copy()).reshape(row["shape"])
    s=torch.from_numpy(np.frombuffer(sb,dtype="<f2").copy()).double().reshape(q.shape[0],-1,1)
    assert torch.isfinite(s).all() and (s>0).all()
    return q,s,r
def discretize(u,r):
    one=torch.ones((),dtype=torch.float64)
    return A.codes(u.double(),one,r)
def real_scale(s0,l):return s0*l.exp().double()
def rounded_scale(s0,l):return A.scales16(real_scale(s0,l))
def bounds(r):return (-8.5,7.5) if r is None else (-r-.5,r+.5)
class Recomputed(torch.autograd.Function):
    @staticmethod
    def forward(ctx,x,latent,s0,a,b,l,r):
        rows,cols=latent.shape;u=(latent+b@a).reshape(rows,-1,G)
        q=discretize(u,r);level=A.vals(q,r);s=rounded_scale(s0,l)
        w=(level*s).float().reshape(rows,cols)
        ctx.save_for_backward(x,latent,s0,a,b,l);ctx.r=r
        return torch.nn.functional.linear(x,w)
    @staticmethod
    def backward(ctx,gout):
        x,latent,s0,a,b,l=ctx.saved_tensors;r=ctx.r
        rows,cols=latent.shape;u=(latent+b@a).reshape(rows,-1,G)
        q=discretize(u,r);level=A.vals(q,r);s=rounded_scale(s0,l)
        w=(level*s).float().reshape(rows,cols);g=gout.reshape(-1,rows);xx=x.reshape(-1,cols)
        gx=(g@w).reshape_as(x) if ctx.needs_input_grad[0] else None
        gw=(g.T@xx).reshape_as(u);lo,hi=bounds(r)
        gu=(gw*s.float()*((u>=lo)&(u<=hi))).reshape(rows,cols)
        ga=b.T@gu;gb=gu@a.T
        # Straight-through gradient for binary16 scale rounding, positive scale bounded by logmul.
        gs=(gw*level.float()).sum(-1,keepdim=True)
        gl=(gs.double()*s0).float()*l.exp()
        return gx,None,None,ga,gb,gl,None
class Linear(torch.nn.Module):
    def __init__(self,w,q,s,r):
        super().__init__();self.r=r;rows,cols=w.shape
        u=(w.reshape(rows,-1,G).double()/s).float();want=q.reshape_as(u);bad=discretize(u,r)!=want
        self.corrections=int(bad.sum())
        if self.corrections:u=torch.where(bad,torch.nextafter(u,A.vals(want,r).float()),u)
        assert torch.equal(discretize(u,r),want),"initial code parity"
        self.register_buffer("latent",u.reshape_as(w).contiguous());self.register_buffer("scale0",s.contiguous())
        self.register_buffer("initial_codes",q.contiguous())
        self.a=torch.nn.Parameter(torch.empty((RANK,cols),dtype=torch.float32));torch.nn.init.uniform_(self.a,-1/math.sqrt(cols),1/math.sqrt(cols))
        self.b=torch.nn.Parameter(torch.zeros((rows,RANK),dtype=torch.float32));self.logmul=torch.nn.Parameter(torch.zeros_like(s,dtype=torch.float32))
        with torch.no_grad():
            qq,ss=self.export(canonical=False);assert torch.equal(qq,q) and torch.equal(ss,s)
    def forward(self,x):return Recomputed.apply(x,self.latent,self.scale0,self.a,self.b,self.logmul,self.r)
    def export(self,canonical=True):
        rows,cols=self.latent.shape;q=discretize((self.latent+self.b@self.a).reshape(rows,-1,G),self.r)
        s=rounded_scale(self.scale0,self.logmul)
        if canonical:s=torch.where((q==0).all(-1,keepdim=True),torch.ones_like(s),s)
        assert torch.isfinite(s).all() and (s>0).all() and torch.equal(s,s.half().double())
        return q.reshape(rows,cols).contiguous(),s.contiguous()
def reference(m,x):
    rows,cols=m.latent.shape;u=(m.latent+m.b@m.a).reshape(rows,-1,G)
    q=discretize(u.detach(),m.r);v=A.vals(q,m.r).float();lo,hi=bounds(m.r)
    cl=u.clamp(lo,hi);ste=v+(cl-cl.detach())
    raw=real_scale(m.scale0,m.logmul);rd=rounded_scale(m.scale0,m.logmul)
    ss=raw+(rd-raw).detach();proxy=ste*ss.float()
    exact=(A.vals(q,m.r)*rd.detach()).float()
    w=(exact+(proxy-proxy.detach())).reshape(rows,cols)
    return torch.nn.functional.linear(x,w)
def selftest():
    torch.manual_seed(SEED)
    for arm,r in (("fixed",2.),("adaptive",2.5),("adaptive",3.),("adaptive",4.),("int4",None)):
        w=torch.linspace(-1,1,512).reshape(8,64);s=torch.full((8,1,1),.25,dtype=torch.float64)
        q=A.codes(w.reshape(8,1,64).double(),s,r).reshape_as(w)
        a=Linear(w,q,s,r);b=Linear(w,q,s,r)
        with torch.no_grad():
            a.b.uniform_(-.5,.5);a.logmul.uniform_(-.2,.2)
            b.a.copy_(a.a);b.b.copy_(a.b);b.logmul.copy_(a.logmul)
        x=torch.randn(3,5,64,requires_grad=True);y=x.detach().clone().requires_grad_()
        out=reference(a,x);v=b(y);assert torch.equal(out,v)
        g=torch.randn_like(out);out.backward(g);v.backward(g)
        for z,k in ((x.grad,y.grad),(a.a.grad,b.a.grad),(a.b.grad,b.b.grad),(a.logmul.grad,b.logmul.grad)):
            torch.testing.assert_close(z,k,rtol=2e-5,atol=2e-6)
        with torch.no_grad():
            qa,sa=a.export();qb,sb=b.export();assert torch.equal(qa,qb) and torch.equal(sa,sb)
        print("ADAPTIVE_QAT_FORWARD_GRADIENT_EXPORT_PASS",arm,r,flush=True)
    print('ADAPTIVE_QAT_FIXTURES_PASS',flush=True)
def make(root,arm):
    assert D.file_sha(root/"model/model.safetensors")==F.MODEL
    init=A.work(root)/"selection.json";assert D.file_sha(init)==SEL
    frozen=read(init);assert frozen["status"]=="ADAPTIVE_CODEBOOKS_FROZEN_BEFORE_EVAL"
    lookup={r["name"]:r for r in frozen["arms"][arm]["matrices"]}
    _,model,mods=C.load(root);torch.manual_seed(SEED)
    for p in model.parameters():p.requires_grad_(False)
    assert set(lookup)=={n for n,_ in mods}
    new=[]
    for name,m in mods:
        q,s,r=initial(root,arm,lookup[name]);assert m.bias is None and q.shape==m.weight.shape
        mod=Linear(m.weight.detach(),q,s,r)
        parent,attr=name.rsplit(".",1);setattr(model.get_submodule(parent),attr,mod);new.append((name,mod))
    del mods
    lr=[p for _,m in new for p in (m.a,m.b)];lp=[m.logmul for _,m in new]
    params=[(n,p) for n,p in model.named_parameters() if p.requires_grad]
    assert sum(p.numel() for p in lr)==2442240 and sum(p.numel() for p in lp)==1658880
    assert sum(p.numel() for _,p in params)==4101120
    opt=torch.optim.AdamW([dict(params=lr,lr=.01),dict(params=lp,lr=.005)],betas=(.9,.999),eps=1e-8,weight_decay=0.)
    return model,new,params,opt,lp
def export(root,arm,new):
    d=work(root);rows=[];cp=d/f"{arm}-final.codes";sp=d/f"{arm}-final.scales"
    rp=d/f"{arm}-final.ratios" if arm=="adaptive" else None
    from contextlib import ExitStack
    with ExitStack() as es,torch.no_grad():
        c=es.enter_context(cp.open("xb"));sfile=es.enter_context(sp.open("xb"))
        rf=es.enter_context(rp.open("xb")) if rp else None
        for n,m in new:
            q,s=m.export();cb=A.pack(q,arm);sb=s.numpy().astype("<f2").tobytes()
            r=dict(name=n,shape=list(q.shape),elements=q.numel(),groups=s.numel(),changed_codes=int((q!=m.initial_codes).sum()),threshold_corrections=m.corrections,
              ratio=m.r,code_offset=c.tell(),code_bytes=len(cb),code_sha256=sha(cb),scale_offset=sfile.tell(),scale_bytes=len(sb),scale_sha256=sha(sb),
              max_abs_log=float(m.logmul.abs().max()))
            if rf:
                rb=np.array([m.r],dtype="<f2").tobytes();r.update(ratio_offset=rf.tell(),ratio_bytes=2,ratio_sha256=sha(rb));rf.write(rb)
            c.write(cb);sfile.write(sb);rows.append(r)
    assert len(rows)==210 and sum(v["groups"] for v in rows)==1658880 and sum(v["elements"] for v in rows)==106168320
    assert sum(v["changed_codes"] for v in rows)>0
    with ExitStack() as es:
        c=es.enter_context(cp.open("rb"));sf=es.enter_context(sp.open("rb"));rf=es.enter_context(rp.open("rb")) if rp else None
        for v in rows:
            for fh,k in ((c,"code"),(sf,"scale"))+(((rf,"ratio"),) if rf else ()):
                assert fh.tell()==v[k+"_offset"];A.check_file(fh,v[k+"_offset"],v[k+"_bytes"],v[k+"_sha256"])
        assert not c.read(1) and not sf.read(1) and (not rf or not rf.read(1))
    paths=[cp,sp]+([rp] if rp else [])
    size=56693376+sum(p.stat().st_size for p in paths)
    assert size=={"fixed":91529856,"adaptive":91530276,"int4":113095296}[arm]
    return rows,{p.name:D.file_sha(p) for p in paths},size
def train(root,arm,start):
    assert arm in ARMS and start in range(0,STEPS,SEG)
    d=work(root);t0=time.monotonic();td=root/"qat-v3";tr=td/"teacher-receipt.json"
    assert D.file_sha(tr)==TEACHER;tr=read(tr);p=td/"train-blocks.npy"
    assert D.file_sha(p)==tr["blocks_sha256"]=="f47345bbfb333e895e74cfdfeb0a89e4c50e2d912d22e2af5f48a28b566d06aa"
    assert tr["steps"]==24 and tr["targets"]==1536;blocks=np.load(p,allow_pickle=False);assert blocks.shape==(24,65)
    assert not (d/f"{arm}-train.json").exists()
    model,new,params,opt,lp=make(root,arm);history=[];segments=[];prev=None
    if start:
        for end in range(SEG,start+1,SEG):
            c=d/f"{arm}-checkpoint-{end:02}.safetensors";rp=d/f"{arm}-segment-{end:02}.json";r=read(rp)
            assert r["start"]==end-SEG and r["end"]==end and r["selection_sha256"]==SEL and r["teacher_sha256"]==TEACHER
            assert r["prior_segment_sha256"]==prev and r["checkpoint_sha256"]==D.file_sha(c)
            assert [x["step"] for x in r["steps"]]==list(range(end-SEG,end))
            history+=r["steps"];prev=D.file_sha(rp);segments.append(dict(end=end,sha256=prev,wall_seconds=r["wall_seconds"],peak_rss_kib=r["peak_rss_kib"]))
        S.restore_state(params,opt,load_file(str(c),device="cpu"),start)
    else:assert not any(d.glob(f"{arm}-segment-*.json"))
    steps=[]
    for i in range(start,start+SEG):
        pf=td/f"teacher-{i:02}.npy";assert D.file_sha(pf)==tr["teacher_logprob_sha256"][i]
        teacher=torch.from_numpy(np.load(pf,allow_pickle=False));x=torch.from_numpy(blocks[i].copy()).view(1,-1)
        opt.zero_grad(set_to_none=True);t=time.monotonic()
        logits=model(input_ids=x,use_cache=False).logits[0,:-1];logp=torch.log_softmax(logits.float(),-1)
        kl=torch.nn.functional.kl_div(logp,teacher,reduction="batchmean",log_target=True)
        ce=torch.nn.functional.nll_loss(logp,x[0,1:]);loss=.75*kl+.25*ce
        assert torch.isfinite(loss);loss.backward()
        gn=torch.nn.utils.clip_grad_norm_([p for _,p in params],1.,error_if_nonfinite=True);opt.step()
        with torch.no_grad():
            for p in lp:p.clamp_(-.5,.5)
        rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss;assert rss<3600000
        r=dict(step=i,loss=float(loss.detach()),kl=float(kl.detach()),ce=float(ce.detach()),grad_norm=float(gn),seconds=time.monotonic()-t,rss_kib=rss)
        steps.append(r);print("ADAPTIVE_QAT_STEP",arm,i,r["loss"],rss,flush=True)
    end=start+SEG;c=d/f"{arm}-checkpoint-{end:02}.safetensors";rp=d/f"{arm}-segment-{end:02}.json"
    assert not c.exists() and not rp.exists();save_file(S.export_state(params,opt),str(c))
    r=dict(status="ADAPTIVE_QAT_SEGMENT_PASS",start=start,end=end,steps=steps,selection_sha256=SEL,teacher_sha256=TEACHER,
      prior_segment_sha256=prev,checkpoint_sha256=D.file_sha(c),wall_seconds=time.monotonic()-t0,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    assert r["peak_rss_kib"]<3600000;D.write_json(rp,r);sr=D.file_sha(rp)
    print("ADAPTIVE_QAT_SEGMENT_PASS",arm,start,end,r["checkpoint_sha256"],flush=True)
    if end!=STEPS:return
    history+=steps;segments.append(dict(end=end,sha256=sr,wall_seconds=r["wall_seconds"],peak_rss_kib=r["peak_rss_kib"]))
    assert [v["step"] for v in history]==list(range(STEPS))
    rows,hashes,size=export(root,arm,new);rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss;assert rss<3600000
    out=dict(status="ADAPTIVE_QAT_COMPLETE_24_STEPS",arm=arm,selection_sha256=SEL,teacher_sha256=TEACHER,
      steps=history,segments=segments,learned_low_rank_parameters=2442240,learned_scale_parameters=1658880,matrices=rows,
      projected_tensor_bytes=size,final_stream_sha256=hashes,changed_codes=sum(x["changed_codes"] for x in rows),
      peak_rss_kib=max(rss,*(v["peak_rss_kib"] for v in segments)),wall_seconds=sum(v["wall_seconds"] for v in segments[:-1])+time.monotonic()-t0)
    D.write_json(d/f"{arm}-train.json",out);print("ADAPTIVE_QAT_COMPLETE",arm,out["changed_codes"],json.dumps(hashes),flush=True)
if __name__=="__main__":
    if sys.argv[1:]==["--self-test"]:C.configure();selftest()
    else:
        C.configure();assert len(sys.argv)==4;train(Path(sys.argv[1]).resolve(),sys.argv[2],int(sys.argv[3]))

