"""QAT72 frozen adaptive/INT4 matrix allocation, CPU only."""
import importlib.util,json,math,resource,sys,time
from pathlib import Path
import numpy as np
import pyarrow.parquet as pq
import torch
HERE=Path(__file__).resolve().parent
def local(p,n):
    s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
Q=local(HERE.parent/"m5-qat-lower-lr/curve.py","q72")
M=local(HERE.parent/"m5-matrix-allocation/matrix.py","matrix")
E=Q.E;T=Q.T;A=T.A;C=Q.C;D=Q.D;F=Q.F
assert D.file_sha(HERE.parent/"m5-qat-lower-lr/curve.py")=="49e7220dee636dfb3268d32bb708f18a6189ef61d595e1ec86bc8de2a956df67"
assert D.file_sha(HERE.parent/"m5-matrix-allocation/matrix.py")=="5e5e020fc5ce04022cf5fec21eeea3c2c26b0835c2f440c15597c909dbf1934b"
PIN="44e16e02399688cb81d438f78566f8adc90240be31b5d63e93bf6f010d31e279"
TEACHER="39f58ffad2271e8631753842ad49d31ca96094aeadcb4e8121da628def77ce7a"
BUDGETS=(32,64,128,256,480)
UNIT=22464
MODES=("reference","int4","prior-int4","adaptive-all")+tuple(f"mix{k}" for k in BUDGETS)
def read(p):return json.loads(p.read_bytes())
def work(root):return root/"qat72-mixed-v1"
def starts(root):
    r=Q.work(root)/"teacher-receipt.json";assert D.file_sha(r)==TEACHER
    prev=read(r)["train_row_starts"]+Q.starts(root)[1]
    eligible=[i for i in range(0,36655,64) if all(abs(i-j)>=64 for j in prev)]
    out=[eligible[i] for i in np.linspace(0,len(eligible)-1,8,dtype=np.int64)]
    assert len(set(out))==8 and min(b-a for a,b in zip(out,out[1:]))>=64
    return out,prev
def prepare(root):
    d=work(root);d.mkdir(exist_ok=False);s,prev=starts(root)
    p=root/"calibration-v1/train.parquet";assert D.file_sha(p)==M.TRAIN_SHA
    assert D.file_sha(root/"model/model.safetensors")==F.MODEL
    rr=pq.read_table(p,columns=["text"])["text"].to_pylist();tok,_,_=C.load(root)
    blocks=[]
    for i in s:
        ids=tok("\n".join(rr[i:i+64]),add_special_tokens=False,verbose=False)["input_ids"]
        assert len(ids)>=128;blocks.append(ids[:128])
    blocks=np.array(blocks,dtype="<i8");assert len(set(map(tuple,blocks)))==8
    for q in (root/"qat-v3/train-blocks.npy",root/"distill-v1/train-blocks.npy",Q.P.work(root)/"train-blocks.npy",Q.work(root)/"train-blocks.npy"):
        assert not {tuple(v[:65]) for v in blocks}&{tuple(v[:65]) for v in np.load(q,allow_pickle=False)}
    p=d/"blocks.npy";np.save(p,blocks,allow_pickle=False)
    rp=d/"calibration.json";D.write_json(rp,dict(status="MIXED_CALIBRATION_FROZEN",tune_row_starts=s[:4],confirmation_row_starts=s[4:],excluded_starts=prev,blocks_sha256=D.file_sha(p),parent_selection_sha256=PIN))
    print("MIXED_CALIBRATION_FROZEN",D.file_sha(rp),s,flush=True)
def blocks(root,pin):
    d=work(root);p=d/"calibration.json";assert D.file_sha(p)==pin;r=read(p);assert r["tune_row_starts"]+r["confirmation_row_starts"]==starts(root)[0]
    p=d/"blocks.npy";assert D.file_sha(p)==r["blocks_sha256"];a=np.load(p,allow_pickle=False);assert a.shape==(8,128)
    return a
class Streams:
    def __init__(self,root,arm):
        self.d=Q.work(root);self.arm=arm;p=self.d/"trained-selection.json";assert D.file_sha(p)==PIN
        sel=read(p);p=self.d/f"{arm}-train.json";assert D.file_sha(p)==sel["arms"][arm]["train_receipt_sha256"];self.r=read(p)
        assert self.r["status"]=="CONTINUATION_COMPLETE_72" and self.r["final_stream_sha256"]==sel["arms"][arm]["final_stream_sha256"]
        for f,h in self.r["final_stream_sha256"].items():assert D.file_sha(self.d/f)==h
        self.rows={r["name"]:r for r in self.r["matrices"]};assert len(self.rows)==210
        init=A.work(root)/"selection.json";assert D.file_sha(init)==T.SEL
        im={r["name"]:r for r in read(init)["arms"][arm]["matrices"]}
        assert all(v["ratio"]==im[n]["ratio"] for n,v in self.rows.items())
    def decode(self,n):
        v=self.rows[n];a=self.arm
        with (self.d/f"{a}-final.codes").open("rb") as f:cb=A.check_file(f,v["code_offset"],v["code_bytes"],v["code_sha256"])
        with (self.d/f"{a}-final.scales").open("rb") as f:sb=A.check_file(f,v["scale_offset"],v["scale_bytes"],v["scale_sha256"])
        rr=v["ratio"]
        if a=="adaptive":
            with (self.d/f"{a}-final.ratios").open("rb") as f:rb=A.check_file(f,v["ratio_offset"],2,v["ratio_sha256"])
            assert float(np.frombuffer(rb,dtype="<f2")[0])==rr
            z=T.P.decode(cb).astype(np.int8)-2
        else:
            u=np.frombuffer(cb,dtype=np.uint8).reshape(-1,32)
            z=np.stack((u&15,u>>4),axis=2).reshape(-1,T.G).astype(np.int8)-8
        q=torch.from_numpy(z.copy());s=torch.from_numpy(np.frombuffer(sb,dtype="<f2").copy()).double().reshape(-1,1)
        assert s.numel()==v["groups"] and torch.isfinite(s).all() and (s>0).all() and q.numel()==v["elements"]
        return (A.vals(q,rr)*s).float().reshape(v["shape"])
    def size(self,n):
        r=self.rows[n];return r["code_bytes"]+r["scale_bytes"]+r.get("ratio_bytes",0)
def setup(root):
    assert D.file_sha(root/"model/model.safetensors")==F.MODEL
    tok,model,mods=C.load(root);mods=sorted(mods,key=lambda v:v[0]);i,p=Streams(root,"int4"),Streams(root,"adaptive")
    assert len(mods)==210 and set(i.rows)==set(p.rows)=={n for n,_ in mods}
    return tok,model,mods,i,p
def assign(mods,i,p,chosen):
    size=56693376
    with torch.no_grad():
        for n,m in mods:
            a=p if n in chosen else i;w=a.decode(n);assert w.shape==m.weight.shape;m.weight.copy_(w);size+=a.size(n)
    return size
def tune(root,start,pin):
    assert start in range(0,210,15);d=work(root);rp=d/f"tune-{start:03}.json";assert not rp.exists()
    _,model,mods,i,p=setup(root);data=blocks(root,pin)[:4];assert assign(mods,i,p,set())==113095296
    base=M.tune_score(model,data);nll=sum(v["nll"] for v in base);out=[];t0=time.monotonic()
    with torch.no_grad():
        for name,m in mods[start:start+15]:
            old=m.weight.detach().clone();m.weight.copy_(p.decode(name));rows=M.tune_score(model,data);m.weight.copy_(old);assert torch.equal(m.weight,old)
            saved=i.size(name)-p.size(name);assert (saved+2)%UNIT==0 and saved>0
            out.append(dict(name=name,units=(saved+2)//UNIT,saved_bytes=saved,rows=rows,delta_nll=sum(v["nll"] for v in rows)-nll))
    assert M.tune_score(model,data)==base
    rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss;assert rss<3600000
    D.write_json(rp,dict(status="QAT_MIXED_TUNE_PASS",start=start,calibration_sha256=pin,baseline=base,matrices=out,seconds=time.monotonic()-t0,peak_rss_kib=rss))
    print("QAT_MIXED_TUNE_PASS",start,len(out),D.file_sha(rp),flush=True)
def choose(rows):
    # Exact nominal group-saving budget; account separately for each two-byte ratio.
    dp={0:(0.,())}
    for r in sorted(rows,key=lambda v:v["name"]):
        n=r["name"];u=r["units"];v=r["delta_nll"];nxt=dp.copy()
        for k,(cost,sel) in dp.items():
            l=k+u
            if l>max(BUDGETS):continue
            cand=(cost+v,sel+(n,))
            if l not in nxt or cand<nxt[l]:nxt[l]=cand
        dp=nxt
    return {f"mix{k}":dict(proxy_delta_nll=dp[k][0],chosen=list(dp[k][1]),saved_bytes=k*UNIT-2*len(dp[k][1])) for k in BUDGETS}
def freeze(root,pin):
    d=work(root);b=[read(d/f"tune-{n:03}.json") for n in range(0,210,15)];base=b[0]["baseline"]
    assert all(v["status"]=="QAT_MIXED_TUNE_PASS" and v["calibration_sha256"]==pin and v["baseline"]==base and len(v["matrices"])==15 for v in b)
    rows=[x for v in b for x in v["matrices"]];assert len({r["name"] for r in rows})==210
    arms=choose(rows);arms["int4"]=dict(chosen=[],saved_bytes=0,proxy_delta_nll=0.)
    arms["adaptive-all"]=dict(chosen=sorted(r["name"] for r in rows),saved_bytes=sum(r["saved_bytes"] for r in rows),proxy_delta_nll=None)
    for a in ("reference","prior-int4"):arms[a]=dict(chosen=None,saved_bytes=None,proxy_delta_nll=None)
    f=d/"selection.json";assert not f.exists()
    D.write_json(f,dict(status="QAT_MIXED_FROZEN",parent_selection_sha256=PIN,calibration_sha256=pin,baseline=base,ablation_rows=rows,arms=arms,tune_sha256=[D.file_sha(d/f"tune-{n:03}.json") for n in range(0,210,15)]))
    print("QAT_MIXED_FROZEN",D.file_sha(f),json.dumps({a:(len(v["chosen"]) if v["chosen"] is not None else None,v["saved_bytes"]) for a,v in arms.items()}),flush=True)
def final_ids(n):
    ex=set(np.linspace(0,n-1,64,dtype=np.int64).tolist());p=[]
    for i in range(64):
        j=(2*i+1)*n//128
        while j in ex or j in p:j+=1
        p.append(j)
    ex|=set(p)
    for _ in range(5):
        pool=[i for i in range(n) if i not in ex];ex|={pool[(2*i+1)*len(pool)//256] for i in range(128)}
    assert len(ex)==768
    pool=[i for i in range(n) if i not in ex];return [pool[(2*i+1)*len(pool)//256] for i in range(128)]
def evaluate(root,mode,pin):
    d=work(root);f=d/"selection.json";assert D.file_sha(f)==pin
    sel=read(f);assert sel["status"]=="QAT_MIXED_FROZEN" and mode in MODES
    tok,model,mods,i,p=setup(root);target=sel["arms"][mode]["chosen"]
    if mode=="reference":size=sum(v.numel() for v in model.parameters())*2
    elif mode=="prior-int4":size=F.decode_model(root,mods,"int4",16)
    else:size=assign(mods,i,p,set(target));assert size==113095296-sel["arms"][mode]["saved_bytes"]
    data=blocks(root,sel["calibration_sha256"])[4:]
    confirmation=M.tune_score(model,data)
    E.ids=final_ids;data,th=E.samples(tok,root);rows=[];t0=time.monotonic()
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
    rp=d/f"eval-{mode}.json";assert not rp.exists()
    D.write_json(rp,dict(status="QAT_MIXED_EVAL_PASS",mode=mode,selection_sha256=pin,eval_token_sha256=th,confirmation=confirmation,projected_tensor_bytes=size,tokens=n,perplexity=math.exp(sum(v["nll"] for v in rows)/n),top1=sum(v["top1"] for v in rows)/n,rows=rows,seconds=time.monotonic()-t0,peak_rss_kib=rss))
    print("QAT_MIXED_EVAL_PASS",mode,n,size,math.exp(sum(v["nll"] for v in rows)/n),flush=True)
if __name__=="__main__":
    C.configure();root=Path(sys.argv[1]).resolve();a=sys.argv[2]
    if a=="prepare":prepare(root)
    elif a=="tune":tune(root,int(sys.argv[3]),sys.argv[4])
    elif a=="freeze":freeze(root,sys.argv[3])
    elif a=="eval":evaluate(root,sys.argv[3],sys.argv[4])
    else:raise ValueError(a)
