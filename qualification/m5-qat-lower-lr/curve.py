"""Matched 48-to-72 lower-LR QAT continuation. CPU, fixed protocol, fresh teacher and holdout."""
import importlib.util,json,math,resource,sys,time
from pathlib import Path
import numpy as np
import torch
import pyarrow.parquet as pq
from safetensors.torch import load_file,save_file
HERE=Path(__file__).resolve().parent
def local(p,n):
    s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
E=local(HERE.parent/"m5-adaptive-qat/evaluate.py","previous")
T=E.T;C=T.C;D=T.D;F=T.F;OLD_IDS=E.ids
assert D.file_sha(HERE.parent/"m5-adaptive-qat/train.py")=="e5aa19d9fe9169362f993b0162c55dace8515d54784da785c98e4a7c9a8cca34"
assert D.file_sha(HERE.parent/"m5-adaptive-qat/evaluate.py")=="a2a9629ace7278bdb5ac6b97ffbd74acb81e6ce56ea5cb35372ca4f49e230ceb"
P=local(HERE.parent/"m5-qat-learning-curve/curve.py","parent_curve")
assert D.file_sha(HERE.parent/"m5-qat-learning-curve/curve.py")=="f0f8a1eb38267c8b4daeb00524cbe6fda25593b6182b58d636a4183d00ee3226"
OLD="a371b9cf1ca89e6640715893de03ca0bb96a518292af76265d98c5977a8e65e8"
PT="41baf2651f721371236c983aa0bd9449f7cdce9b90bcef22456c6730696e4334"
LR=(.005,.0025)
PINS={
"calibration-v1/moments-receipt.json":("f59d5a45f617f4e37bca75ec6da60b569a0d2b7925a9a8ce9dd448fc3774e572","train_row_starts"),
"distill-v1/teacher-receipt.json":("8df4e20a23fe36bb5172d1965385f2a95be6d6db9129773057966ad42dba042d","train_row_starts"),
"qat-v3/teacher-receipt.json":(T.TEACHER,"train_row_starts"),
"mixed-v1/selection.json":("3060a5ca63a657784a37a75e1f00471dc75d38c1cc428fd9469310caec5f0d07","tune_row_starts"),
"matrix-fp16-v1/selection.json":("2909016eaffd4efbc823a3df94de085835df07916211f043f745047c44ad630b","tune_row_starts")}
CP={"fixed":"30e928bb5e57b2cb8bf245a6f694a4d1cc97aa0d9d45b2333c99c9539a2e74b6","adaptive":"9cd55fc1543f17fc3296f784b673684ccaf10ecc67e64dd9f2d96f8ac69b93ad","int4":"6e5d36c4ee2838d4605f26cbfefd8e7e2258827940ed75ce348421e0bc098e8f"}
ARMS=T.ARMS
def read(p):return json.loads(p.read_bytes())
def work(root):return root/"adaptive-qat-72-v1"
def old(root):
    d=P.work(root);p=d/"trained-selection.json";assert D.file_sha(p)==OLD
    return d,read(p)
def starts(root):
    prior=[]
    p=P.work(root)/"teacher-receipt.json";assert D.file_sha(p)==PT;prior+=read(p)["train_row_starts"]
    for f,(h,k) in PINS.items():
        p=root/f;assert D.file_sha(p)==h;prior+=read(p)[k]
    # Fixed 64-row lattice; exclude every prior 64-row region.
    candidates=[i for i in range(0,36655,64) if all(abs(i-j)>=64 for j in prior)]
    out=[candidates[i] for i in np.linspace(0,len(candidates)-1,24,dtype=np.int64)]
    assert len(set(out))==24 and all(b-a>=64 for a,b in zip(out,out[1:]))
    assert all(abs(i-j)>=64 for i in out for j in prior)
    return out,prior
def teacher(root):
    d=work(root);d.mkdir(exist_ok=False);s,prior=starts(root)
    p=root/"calibration-v1/train.parquet";assert D.file_sha(p)=="e83889baabc497075506f91975be5fac0d45c5290b6b20582c8cd1e853d0c9f7"
    assert D.file_sha(root/"model/model.safetensors")==F.MODEL
    rows=pq.read_table(p,columns=["text"])["text"].to_pylist();assert len(rows)==36718
    tok,model,_=C.load(root);blocks=[]
    for i in s:
        ids=tok("\n".join(rows[i:i+64]),add_special_tokens=False,verbose=False)["input_ids"]
        assert len(ids)>=65;blocks.append(ids[:65])
    blocks=np.array(blocks,dtype="<i8")
    # Even identical token windows from different rows must be excluded.
    assert len({tuple(x) for x in blocks})==24
    for q in (root/"qat-v3/train-blocks.npy",root/"distill-v1/train-blocks.npy",P.work(root)/"train-blocks.npy"):
        assert not set(map(tuple,blocks)) & {tuple(x[:65]) for x in np.load(q,allow_pickle=False)}
    p=d/"train-blocks.npy";np.save(p,blocks,allow_pickle=False);hs=[]
    with torch.inference_mode():
        for j,b in enumerate(blocks):
            lp=torch.log_softmax(model(input_ids=torch.from_numpy(b.copy()).view(1,-1),use_cache=False).logits[0,:-1].float(),-1).contiguous()
            assert lp.shape==(64,49152) and torch.isfinite(lp).all()
            f=d/f"teacher-{j:02}.npy";np.save(f,lp.numpy(),allow_pickle=False);hs.append(D.file_sha(f))
    D.write_json(d/"teacher-receipt.json",dict(status="CONTINUATION_TEACHER_FROZEN",train_row_starts=s,excluded_starts=prior,blocks_sha256=D.file_sha(p),teacher_logprob_sha256=hs,targets=1536,steps=24))
    print("CONTINUATION_TEACHER_FROZEN",D.file_sha(d/"teacher-receipt.json"),s,flush=True)
def verify_parent(root,arm):
    d,sel=old(root);p=d/f"{arm}-train.json";assert D.file_sha(p)==sel["arms"][arm]["train_receipt_sha256"];r=read(p)
    cp,prev,h,segs=P.chain(root,arm,48,PT)
    assert r["steps"]==h and r["segments"]==segs and r["status"]=="CONTINUATION_COMPLETE_48"
    assert D.file_sha(cp)=={"fixed":"01125087c80dce379ed67c29aa6aa2531a2cfa685ea8f7d12de414840c70cfde","adaptive":"26c7dc367074e097f594a77f6ea7ef0384daa1a5d003c277ab8d3c670802f945","int4":"ff3abfa2ee0b74a76aa891bdfd89fd6af53eb98b44edc19cdddde9d2ac922ab9"}[arm]
    return cp,prev
def chain(root,arm,end,teacherpin):
    d=work(root);cp,prev=verify_parent(root,arm);history=[];segments=[]
    for e in range(52,end+1,4):
        sp=d/f"{arm}-segment-{e:02}.json";s=read(sp);cp=d/f"{arm}-checkpoint-{e:02}.safetensors"
        assert s["start"]==e-4 and s["end"]==e and s["prior_segment_sha256"]==prev and s["teacher_sha256"]==teacherpin and s["checkpoint_sha256"]==D.file_sha(cp)
        assert [x["step"] for x in s["steps"]]==list(range(e-4,e))
        prev=D.file_sha(sp);history+=s["steps"];segments.append(dict(end=e,sha256=prev,wall_seconds=s["wall_seconds"],peak_rss_kib=s["peak_rss_kib"]))
    return cp,prev,history,segments
def train(root,arm,start,teacherpin):
    assert arm in ARMS and start in range(48,72,4);d=work(root);t0=time.monotonic()
    p=d/"teacher-receipt.json";assert D.file_sha(p)==teacherpin;tr=read(p)
    assert tr["train_row_starts"]==starts(root)[0] and tr["targets"]==1536
    p=d/"train-blocks.npy";assert D.file_sha(p)==tr["blocks_sha256"];blocks=np.load(p,allow_pickle=False);assert blocks.shape==(24,65)
    cp,prev,history,segments=chain(root,arm,start,teacherpin)
    end=start+4;c=d/f"{arm}-checkpoint-{end:02}.safetensors";rp=d/f"{arm}-segment-{end:02}.json"
    assert not c.exists() and not rp.exists() and not (d/f"{arm}-train.json").exists()
    model,new,params,opt,lp=T.make(root,arm);T.S.restore_state(params,opt,load_file(str(cp),device="cpu"),start)
    assert tuple(g["lr"] for g in opt.param_groups)==(.01,.005)
    for g,lr in zip(opt.param_groups,LR):g["lr"]=lr
    assert tuple(g["lr"] for g in opt.param_groups)==LR
    steps=[]
    for i in range(start,end):
        j=i-48;pf=d/f"teacher-{j:02}.npy";assert D.file_sha(pf)==tr["teacher_logprob_sha256"][j]
        teacher=torch.from_numpy(np.load(pf,allow_pickle=False));x=torch.from_numpy(blocks[j].copy()).view(1,-1)
        assert teacher.shape==(64,49152)
        opt.zero_grad(set_to_none=True);t=time.monotonic()
        logp=torch.log_softmax(model(input_ids=x,use_cache=False).logits[0,:-1].float(),-1)
        kl=torch.nn.functional.kl_div(logp,teacher,reduction="batchmean",log_target=True);ce=torch.nn.functional.nll_loss(logp,x[0,1:]);loss=.75*kl+.25*ce
        assert torch.isfinite(loss);loss.backward()
        gn=torch.nn.utils.clip_grad_norm_([p for _,p in params],1.,error_if_nonfinite=True);opt.step()
        with torch.no_grad():
            for p in lp:p.clamp_(-.5,.5)
        rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss;assert rss<3600000
        row=dict(step=i,lr=list(LR),loss=float(loss.detach()),kl=float(kl.detach()),ce=float(ce.detach()),grad_norm=float(gn),seconds=time.monotonic()-t,rss_kib=rss)
        steps.append(row);print("CONTINUATION_STEP",arm,i,row["loss"],rss,flush=True)
    save_file(T.S.export_state(params,opt),str(c))
    r=dict(status="CONTINUATION_SEGMENT_PASS",start=start,end=end,steps=steps,teacher_sha256=teacherpin,prior_segment_sha256=prev,checkpoint_sha256=D.file_sha(c),wall_seconds=time.monotonic()-t0,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    assert r["peak_rss_kib"]<3600000;D.write_json(rp,r);print("CONTINUATION_SEGMENT_PASS",arm,end,r["checkpoint_sha256"],flush=True)
    if end!=72:return
    history+=steps;segments.append(dict(end=end,sha256=D.file_sha(rp),wall_seconds=r["wall_seconds"],peak_rss_kib=r["peak_rss_kib"]))
    assert [x["step"] for x in history]==list(range(48,72))
    T.work=work;rows,hashes,size=T.export(root,arm,new)
    rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss;assert rss<3600000
    D.write_json(d/f"{arm}-train.json",dict(status="CONTINUATION_COMPLETE_72",arm=arm,teacher_sha256=teacherpin,parent_selection_sha256=OLD,steps=history,segments=segments,matrices=rows,projected_tensor_bytes=size,final_stream_sha256=hashes,changed_codes=sum(x["changed_codes"] for x in rows),peak_rss_kib=max(rss,*(s["peak_rss_kib"] for s in segments))))
    print("CONTINUATION_COMPLETE_72",arm,flush=True)
def freeze(root,teacherpin):
    d=work(root);out={}
    for arm in ARMS:
        p=d/f"{arm}-train.json";r=read(p);_,_,h,segs=chain(root,arm,72,teacherpin)
        assert r["status"]=="CONTINUATION_COMPLETE_72" and r["steps"]==h and r["segments"]==segs
        assert r["teacher_sha256"]==teacherpin and r["parent_selection_sha256"]==OLD
        for f,hh in r["final_stream_sha256"].items():assert D.file_sha(d/f)==hh
        out[arm]=dict(train_receipt_sha256=D.file_sha(p),final_stream_sha256=r["final_stream_sha256"],projected_tensor_bytes=r["projected_tensor_bytes"],changed_codes=r["changed_codes"])
    D.write_json(d/"trained-selection.json",dict(status="CONTINUATION_FROZEN_BEFORE_EVAL",parent_selection_sha256=OLD,teacher_sha256=teacherpin,arms=out))
    print("CONTINUATION_FROZEN",D.file_sha(d/"trained-selection.json"),flush=True)
def ids(n):
    old=set(np.linspace(0,n-1,64,dtype=np.int64).tolist());p=[]
    for i in range(64):
        j=(2*i+1)*n//128
        while j in old or j in p:j+=1
        p.append(j)
    ex=old|set(p)|set(T.A.M.final_indices(n))|set(T.A.fresh_ids(n))|set(OLD_IDS(n))|set(P.ids(n));assert len(ex)==640
    pool=[i for i in range(n) if i not in ex];r=[pool[(2*i+1)*len(pool)//256] for i in range(128)]
    assert len(set(r))==128 and not ex.intersection(r);return r
MODES=("reference","fixed-48","adaptive-48","int4-48","fixed-72","adaptive-72","int4-72","int4-24","prior-int4")
def evaluate(root,mode,pin):
    assert mode in MODES;d=work(root);p=d/"trained-selection.json";assert D.file_sha(p)==pin
    sel=read(p);assert sel["status"]=="CONTINUATION_FROZEN_BEFORE_EVAL" and sel["parent_selection_sha256"]==OLD
    od,osel=old(root);assert D.file_sha(root/"model/model.safetensors")==F.MODEL
    tok,model,mods=C.load(root);t0=time.monotonic()
    if mode=="reference":size=sum(p.numel() for p in model.parameters())*2
    elif mode=="prior-int4":size=F.decode_model(root,mods,"int4",16)
    else:
        arm,step=mode.rsplit("-",1)
        if step=="72":T.work=work;size=E.final_weights(root,arm,mods,sel)
        elif step=="48":T.work=P.work;size=E.final_weights(root,arm,mods,osel)
        else:
            assert step=="24";_,s24=P.old(root);size=E.final_weights(root,arm,mods,s24)
    E.ids=ids;data,th=E.samples(tok,root);rows=[]
    with torch.inference_mode():
        for base in range(0,len(data),4):
            group=data[base:base+4];n=max(len(v) for _,v in group)
            x=torch.zeros((len(group),n),dtype=torch.long);mask=torch.zeros_like(x)
            for j,(_,v) in enumerate(group):x[j,:len(v)]=torch.tensor(v);mask[j,:len(v)]=1
            logits=model(input_ids=x,attention_mask=mask,use_cache=False).logits
            for j,(doc,v) in enumerate(group):
                l=logits[j,:len(v)-1];y=x[j,1:len(v)];loss=torch.nn.functional.cross_entropy(l,y,reduction="none")
                assert torch.isfinite(loss).all();rows.append(dict(document=doc,count=len(v)-1,nll=float(loss.double().sum()),top1=int((l.argmax(-1)==y).sum())))
    n=sum(v["count"] for v in rows);rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss;assert rss<3600000
    r=dict(status="CONTINUATION_EVAL_PASS",mode=mode,trained_selection_sha256=pin,eval_token_sha256=th,tokens=n,projected_tensor_bytes=size,perplexity=math.exp(sum(v["nll"] for v in rows)/n),top1=sum(v["top1"] for v in rows)/n,rows=rows,seconds=time.monotonic()-t0,peak_rss_kib=rss)
    D.write_json(d/f"eval-{mode}.json",r);print("CONTINUATION_EVAL_PASS",mode,r["perplexity"],r["top1"],n,flush=True)
if __name__=="__main__":
    C.configure();root=Path(sys.argv[1]).resolve();action=sys.argv[2]
    if action=="teacher":teacher(root)
    elif action=="train":train(root,sys.argv[3],int(sys.argv[4]),sys.argv[5])
    elif action=="freeze":freeze(root,sys.argv[3])
    elif action=="eval":evaluate(root,sys.argv[3],sys.argv[4])
    else:raise ValueError(action)

