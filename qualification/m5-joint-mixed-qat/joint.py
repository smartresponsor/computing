"""Joint mixed QAT, fixed allocation; stitched optimizer state."""
import importlib.util,json,math,resource,sys,time
from pathlib import Path
import numpy as np
import pyarrow.parquet as pq
import torch
from safetensors.torch import load_file,save_file
HERE=Path(__file__).resolve().parent
def local(p,n):
    s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
M=local(HERE.parent/"m5-qat-mixed-allocation/mix.py","mix")
Q=M.Q;T=M.T;E=M.E;A=M.A;C=M.C;D=M.D;F=M.F
assert D.file_sha(HERE.parent/"m5-qat-mixed-allocation/mix.py")=="63f34f307ea0f1dd93787a7c64a416c8bc92283bf1c7c35c27fba19e4ab38501"
ALLOC="fc020d3fbe7e2bb679a44ee775129f067aaf9eabfc2d35306bcf4c97e8762e7d"
CAL="7a9bd82467cdb20f993cba8f32b29cdaf36a4bf3dd0b780bfe594c6836c50223"
CP={"adaptive":"7f48a7a55a6404f704033cbf186937073596bb6d8c6c64ebdee35e1cfdfc10b9","int4":"52b3c088838c3feefc242ecd0ce95defa314c359c77bb27524eb5a19389b6c43"}
ARMS=("mixed","int4");LR=(.005,.0025);START=72;END=96;SEG=2
MODES=("reference","prior-int4","int4-72","mixed-72","int4-96","mixed-96")
def read(p):return json.loads(p.read_bytes())
def work(root):return root/"joint-mix256-v1"
def allocation(root):
    p=M.work(root)/"selection.json";assert D.file_sha(p)==ALLOC
    a=read(p)["arms"]["mix256"];assert len(a["chosen"])==68 and a["saved_bytes"]==5750648
    return set(a["chosen"])
def starts(root):
    p=M.work(root)/"calibration.json";assert D.file_sha(p)==CAL
    s=read(p);prior=s["excluded_starts"]+s["tune_row_starts"]+s["confirmation_row_starts"]
    eligible=[i for i in range(0,36655,64) if all(abs(i-j)>=64 for j in prior)]
    out=[eligible[i] for i in np.linspace(0,len(eligible)-1,48,dtype=np.int64)]
    assert len(set(out))==48 and min(b-a for a,b in zip(out,out[1:]))>=64
    return out,prior
def teacher(root):
    d=work(root);d.mkdir(exist_ok=False);s,prior=starts(root);p=root/"calibration-v1/train.parquet";assert D.file_sha(p)==M.M.TRAIN_SHA
    assert D.file_sha(root/"model/model.safetensors")==F.MODEL
    tok,model,_=C.load(root);rr=pq.read_table(p,columns=["text"])["text"].to_pylist();blocks=[]
    for i in s:
        ids=tok("\n".join(rr[i:i+64]),add_special_tokens=False,verbose=False)["input_ids"];assert len(ids)>=65;blocks.append(ids[:65])
    data=np.array(blocks,dtype="<i8");assert len(set(map(tuple,data)))==48
    for q in (root/"qat-v3/train-blocks.npy",root/"distill-v1/train-blocks.npy",Q.P.work(root)/"train-blocks.npy",Q.work(root)/"train-blocks.npy",M.work(root)/"blocks.npy"):
        assert not set(map(tuple,data))&{tuple(v[:65]) for v in np.load(q,allow_pickle=False)}
    p=d/"blocks.npy";np.save(p,data,allow_pickle=False);hs=[]
    with torch.inference_mode():
        for j,b in enumerate(data):
            lp=torch.log_softmax(model(input_ids=torch.from_numpy(b.copy()).view(1,-1),use_cache=False).logits[0,:-1].float(),-1).contiguous()
            assert lp.shape==(64,49152) and torch.isfinite(lp).all()
            f=d/f"teacher-{j:02}.npy";np.save(f,lp.numpy(),allow_pickle=False);hs.append(D.file_sha(f))
    f=d/"teacher-receipt.json";D.write_json(f,dict(status="JOINT_TEACHER_FROZEN",train_row_starts=s,excluded_starts=prior,blocks_sha256=D.file_sha(p),teacher_logprob_sha256=hs,targets=3072,steps=24,allocation_sha256=ALLOC))
    print("JOINT_TEACHER_FROZEN",D.file_sha(f),s,flush=True)
def make(root,arm):
    assert D.file_sha(root/"model/model.safetensors")==F.MODEL
    choose=allocation(root) if arm=="mixed" else set();init=A.work(root)/"selection.json";assert D.file_sha(init)==T.SEL
    init=read(init);look={a:{r["name"]:r for r in init["arms"][a]["matrices"]} for a in ("adaptive","int4")}
    _,model,mods=C.load(root);torch.manual_seed(T.SEED)
    for p in model.parameters():p.requires_grad_(False)
    new=[]
    for name,m in mods:
        fmt="adaptive" if name in choose else "int4"
        q,s,r=T.initial(root,fmt,look[fmt][name]);assert m.bias is None and q.shape==m.weight.shape
        mod=T.Linear(m.weight.detach(),q,s,r);parent,attr=name.rsplit(".",1);setattr(model.get_submodule(parent),attr,mod);new.append((name,fmt,mod))
    lr=[p for _,_,m in new for p in (m.a,m.b)];lp=[m.logmul for _,_,m in new];params=[(n,p) for n,p in model.named_parameters() if p.requires_grad]
    assert sum(p.numel() for p in lr)==2442240 and sum(p.numel() for p in lp)==1658880
    opt=torch.optim.AdamW([dict(params=lr,lr=LR[0]),dict(params=lp,lr=LR[1])],betas=(.9,.999),eps=1e-8,weight_decay=0.)
    return model,new,params,opt,lp
def initial(root,arm,new,params,opt):
    p=Q.work(root)/"trained-selection.json";assert D.file_sha(p)==M.PIN
    s=read(p);parents={};weights={}
    for a in ("adaptive","int4"):
        cp,_,_,_=Q.chain(root,a,72,M.TEACHER);assert D.file_sha(cp)==CP[a]
        parents[a]=load_file(str(cp),device="cpu");t=Q.work(root)/f"{a}-train.json";assert D.file_sha(t)==s["arms"][a]["train_receipt_sha256"]
        weights[a]={r["name"]:r for r in read(t)["matrices"]}
    fm={n:a for n,a,_ in new}
    state={n+"."+k:parents[fm[n.rsplit(".",1)[0]]][n+"."+k] for n,_ in params for k in ("param","step","exp_avg","exp_avg_sq")}
    T.S.restore_state(params,opt,state,START)
    with torch.no_grad():
        for n,a,m in new:
            q,sc=m.export();cb=A.pack(q,a);sb=sc.numpy().astype("<f2").tobytes();v=weights[a][n]
            assert T.sha(cb)==v["code_sha256"] and T.sha(sb)==v["scale_sha256"] and m.r==v["ratio"]
    print("JOINT_PARENT_PARITY_PASS",arm,len(new),flush=True)
def chain(root,arm,end,pin):
    d=work(root);prev=None;hist=[];ss=[];cp=None
    for e in range(START+SEG,end+1,SEG):
        rp=d/f"{arm}-segment-{e}.json";r=read(rp);cp=d/f"{arm}-checkpoint-{e}.safetensors"
        assert r["status"]=="JOINT_SEGMENT_PASS" and r["start"]==e-SEG and r["end"]==e and r["prior_segment_sha256"]==prev and r["checkpoint_sha256"]==D.file_sha(cp) and r["teacher_sha256"]==pin
        assert [v["step"] for v in r["steps"]]==list(range(e-SEG,e))
        prev=D.file_sha(rp);hist+=r["steps"];ss.append(dict(end=e,sha256=prev,wall_seconds=r["wall_seconds"],peak_rss_kib=r["peak_rss_kib"]))
    return cp,prev,hist,ss
def export(root,arm,new):
    from contextlib import ExitStack
    d=work(root);cp=d/f"{arm}.codes";sp=d/f"{arm}.scales";rp=d/f"{arm}.ratios" if arm=="mixed" else None
    mp=d/f"{arm}.format-map" if arm=="mixed" else None;rows=[]
    with ExitStack() as es,torch.no_grad():
        c=es.enter_context(cp.open("xb"));s=es.enter_context(sp.open("xb"));rf=es.enter_context(rp.open("xb")) if rp else None
        for n,a,m in new:
            q,sc=m.export();cb=A.pack(q,a);sb=sc.numpy().astype("<f2").tobytes()
            v=dict(name=n,format=a,shape=list(q.shape),elements=q.numel(),groups=sc.numel(),ratio=m.r,code_offset=c.tell(),code_bytes=len(cb),code_sha256=T.sha(cb),scale_offset=s.tell(),scale_bytes=len(sb),scale_sha256=T.sha(sb))
            if a=="adaptive":
                rb=np.array([m.r],dtype="<f2").tobytes();v.update(ratio_offset=rf.tell(),ratio_bytes=2,ratio_sha256=T.sha(rb));rf.write(rb)
            c.write(cb);s.write(sb);rows.append(v)
    if mp:mp.write_bytes(np.packbits(np.array([v["format"]=="adaptive" for v in rows],dtype=np.uint8),bitorder="little").tobytes());assert mp.stat().st_size==27
    paths=[cp,sp]+([rp,mp] if rp else []);size=56693376+sum(p.stat().st_size for p in paths)
    assert size==(107344675 if arm=="mixed" else 113095296)
    assert len(rows)==210 and sum(v["groups"] for v in rows)==1658880 and sum(v["elements"] for v in rows)==106168320
    return rows,{p.name:D.file_sha(p) for p in paths},size
def train(root,arm,start,pin):
    assert arm in ARMS and start in range(START,END,SEG);d=work(root);t0=time.monotonic()
    p=d/"teacher-receipt.json";assert D.file_sha(p)==pin;tr=read(p);assert tr["train_row_starts"]==starts(root)[0] and tr["targets"]==3072
    p=d/"blocks.npy";assert D.file_sha(p)==tr["blocks_sha256"];blocks=np.load(p,allow_pickle=False);assert blocks.shape==(48,65)
    cp,prev,hist,ss=chain(root,arm,start,pin);model,new,params,opt,lp=make(root,arm)
    if cp is None:initial(root,arm,new,params,opt)
    else:T.S.restore_state(params,opt,load_file(str(cp),device="cpu"),start)
    end=start+SEG;c=d/f"{arm}-checkpoint-{end}.safetensors";rp=d/f"{arm}-segment-{end}.json";assert not c.exists() and not rp.exists()
    steps=[]
    for step in range(start,end):
        opt.zero_grad(set_to_none=True);t=time.monotonic();losses=[];kls=[];ces=[]
        for j in (2*(step-START),2*(step-START)+1):
            f=d/f"teacher-{j:02}.npy";assert D.file_sha(f)==tr["teacher_logprob_sha256"][j]
            teacher=torch.from_numpy(np.load(f,allow_pickle=False));x=torch.from_numpy(blocks[j].copy()).view(1,-1)
            logp=torch.log_softmax(model(input_ids=x,use_cache=False).logits[0,:-1].float(),-1)
            kl=torch.nn.functional.kl_div(logp,teacher,reduction="batchmean",log_target=True);ce=torch.nn.functional.nll_loss(logp,x[0,1:]);loss=.75*kl+.25*ce
            assert torch.isfinite(loss);(loss*.5).backward();losses.append(float(loss.detach()));kls.append(float(kl.detach()));ces.append(float(ce.detach()))
        gn=torch.nn.utils.clip_grad_norm_([v for _,v in params],1.,error_if_nonfinite=True);opt.step()
        with torch.no_grad():
            for p in lp:p.clamp_(-.5,.5)
        rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss;assert rss<3600000
        steps.append(dict(step=step,loss=sum(losses)/2,kl=sum(kls)/2,ce=sum(ces)/2,grad_norm=float(gn),targets=128,lr=list(LR),rss_kib=rss,seconds=time.monotonic()-t))
        print("JOINT_STEP",arm,step,steps[-1]["loss"],rss,flush=True)
    save_file(T.S.export_state(params,opt),str(c));r=dict(status="JOINT_SEGMENT_PASS",start=start,end=end,steps=steps,teacher_sha256=pin,prior_segment_sha256=prev,checkpoint_sha256=D.file_sha(c),wall_seconds=time.monotonic()-t0,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    D.write_json(rp,r);print("JOINT_SEGMENT_PASS",arm,end,r["checkpoint_sha256"],flush=True)
    if end!=END:return
    hist+=steps;ss.append(dict(end=end,sha256=D.file_sha(rp),wall_seconds=r["wall_seconds"],peak_rss_kib=r["peak_rss_kib"]))
    rows,hashes,size=export(root,arm,new)
    D.write_json(d/f"{arm}-train.json",dict(status="JOINT_COMPLETE_96",arm=arm,steps=hist,segments=ss,teacher_sha256=pin,allocation_sha256=ALLOC,matrices=rows,final_stream_sha256=hashes,projected_tensor_bytes=size))
    print("JOINT_COMPLETE_96",arm,size,flush=True)
def freeze(root,pin):
    d=work(root);out={}
    for a in ARMS:
        p=d/f"{a}-train.json";r=read(p);_,_,h,ss=chain(root,a,END,pin);assert r["status"]=="JOINT_COMPLETE_96" and r["steps"]==h and r["segments"]==ss
        for f,z in r["final_stream_sha256"].items():assert D.file_sha(d/f)==z
        out[a]=dict(train_sha256=D.file_sha(p),final_stream_sha256=r["final_stream_sha256"],projected_tensor_bytes=r["projected_tensor_bytes"])
    p=d/"selection.json";assert not p.exists();D.write_json(p,dict(status="JOINT_FROZEN",teacher_sha256=pin,allocation_sha256=ALLOC,arms=out));print("JOINT_FROZEN",D.file_sha(p),flush=True)
def load_final(root,arm,mods,sel):
    d=work(root);p=d/f"{arm}-train.json";assert D.file_sha(p)==sel["arms"][arm]["train_sha256"];r=read(p)
    for f,h in r["final_stream_sha256"].items():assert D.file_sha(d/f)==h
    rs={v["name"]:v for v in r["matrices"]};assert set(rs)=={n for n,_ in mods}
    choose=allocation(root) if arm=="mixed" else set()
    if arm=="mixed":
        bits=np.unpackbits(np.frombuffer((d/f"{arm}.format-map").read_bytes(),dtype=np.uint8),bitorder="little")
        assert list(bits[:210])==[int(v["format"]=="adaptive") for v in r["matrices"]] and not bits[210:].any()
    with torch.no_grad():
        for n,m in mods:
            v=rs[n];a=v["format"];assert a==("adaptive" if n in choose else "int4")
            with (d/f"{arm}.codes").open("rb") as f:cb=A.check_file(f,v["code_offset"],v["code_bytes"],v["code_sha256"])
            with (d/f"{arm}.scales").open("rb") as f:sb=A.check_file(f,v["scale_offset"],v["scale_bytes"],v["scale_sha256"])
            if a=="adaptive":
                with (d/f"{arm}.ratios").open("rb") as f:rb=A.check_file(f,v["ratio_offset"],2,v["ratio_sha256"])
                assert float(np.frombuffer(rb,dtype="<f2")[0])==v["ratio"];z=T.P.decode(cb).astype(np.int8)-2
            else:
                x=np.frombuffer(cb,dtype=np.uint8).reshape(-1,32);z=np.stack((x&15,x>>4),axis=2).reshape(-1,T.G).astype(np.int8)-8
            q=torch.from_numpy(z.copy());sc=torch.from_numpy(np.frombuffer(sb,dtype="<f2").copy()).double().reshape(-1,1)
            assert q.numel()==m.weight.numel() and torch.isfinite(sc).all() and (sc>0).all()
            m.weight.copy_((A.vals(q,v["ratio"])*sc).float().reshape_as(m.weight))
    return r["projected_tensor_bytes"]
def ids(n):
    ex=set(np.linspace(0,n-1,64,dtype=np.int64));p=[]
    for i in range(64):
        j=(2*i+1)*n//128
        while j in ex or j in p:j+=1
        p.append(j)
    ex|=set(p)
    for _ in range(6):
        pool=[j for j in range(n) if j not in ex];ex|={pool[(2*i+1)*len(pool)//256] for i in range(128)}
    assert len(ex)==896
    pool=[j for j in range(n) if j not in ex];return [pool[(2*i+1)*len(pool)//256] for i in range(128)]
def evaluate(root,mode,pin):
    d=work(root);p=d/"selection.json";assert D.file_sha(p)==pin;sel=read(p);assert sel["status"]=="JOINT_FROZEN" and mode in MODES
    tok,model,mods=C.load(root)
    if mode=="reference":size=sum(p.numel() for p in model.parameters())*2
    elif mode=="prior-int4":size=F.decode_model(root,mods,"int4",16)
    elif mode.endswith("-72"):
        i,p=M.Streams(root,"int4"),M.Streams(root,"adaptive")
        size=M.assign(mods,i,p,allocation(root) if mode=="mixed-72" else set())
        if mode=="mixed-72":size+=27
    else:size=load_final(root,mode[:-3],mods,sel)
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
    rp=d/f"eval-{mode}.json";assert not rp.exists();D.write_json(rp,dict(status="JOINT_EVAL_PASS",mode=mode,selection_sha256=pin,eval_token_sha256=th,projected_tensor_bytes=size,tokens=n,perplexity=math.exp(sum(v["nll"] for v in rows)/n),top1=sum(v["top1"] for v in rows)/n,rows=rows,seconds=time.monotonic()-t0,peak_rss_kib=rss));print("JOINT_EVAL_PASS",mode,n,size,math.exp(sum(v["nll"] for v in rows)/n),flush=True)
if __name__=="__main__":
    C.configure();root=Path(sys.argv[1]).resolve();a=sys.argv[2]
    if a=="teacher":teacher(root)
    elif a=="train":train(root,sys.argv[3],int(sys.argv[4]),sys.argv[5])
    elif a=="freeze":freeze(root,sys.argv[3])
    elif a=="eval":evaluate(root,sys.argv[3],sys.argv[4])
    else:raise ValueError(a)
