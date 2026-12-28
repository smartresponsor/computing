"""Exact single-matrix ablations; frozen binary16 code/scale streams, CPU-only."""
import importlib.util,json,math,resource,sys,time
from pathlib import Path
import numpy as np
import pyarrow.parquet as pq
import torch
HERE=Path(__file__).resolve().parent
sp=importlib.util.spec_from_file_location("scale",HERE.parent/"m5-scale-fp16/screen.py")
F=importlib.util.module_from_spec(sp);sp.loader.exec_module(F)
D=F.D;C=F.C;sha=C.sha; G=64;UNIT=17280;BUDGETS=(32,96,240,480)
assert D.file_sha(HERE.parent/"m5-scale-fp16/screen.py")=="6ba74f46c47610ff90248208f549ea738fde81defc0a08b78175c148bc8a7c22"
RECEIPT="666d5176c23dcf7d354b3a2e2c9a19eafc62d671d90aee593abc6ba08c2c416f"
assert D.file_sha(HERE.parent/"m5-scale-fp16/receipt.json")==RECEIPT
TRAIN_SHA="e83889baabc497075506f91975be5fac0d45c5290b6b20582c8cd1e853d0c9f7"
def work(root):return root/"matrix-fp16-v1"
def read(p):return json.loads(p.read_bytes())
def tune_tokens(tok,root):
    p=root/"calibration-v1/train.parquet";assert D.file_sha(p)==TRAIN_SHA
    rr=pq.read_table(p,columns=["text"])["text"].to_pylist()
    prior=[]
    for f,key in (("calibration-v1/moments-receipt.json","train_row_starts"),("distill-v1/teacher-receipt.json","train_row_starts"),("qat-v3/teacher-receipt.json","train_row_starts"),("mixed-v1/selection.json","tune_row_starts")):
        prior+=read(root/f)[key]
    eligible=[i for i in np.linspace(0,len(rr)-64,401,dtype=np.int64).tolist() if all(abs(i-j)>=64 for j in prior)]
    assert len(eligible)>=4
    starts=[eligible[i] for i in np.linspace(0,len(eligible)-1,4,dtype=np.int64)]
    assert len(set(starts))==4 and all(b-a>=64 for a,b in zip(starts,starts[1:]))
    blocks=[]
    for i in starts:
        ids=tok("\n".join(rr[i:i+64]),add_special_tokens=False,verbose=False)["input_ids"]
        assert len(ids)>=128;blocks.append(ids[:128])
    data=np.array(blocks,dtype="<i8")
    return data,starts,sha(data.tobytes())
class Streams:
    def __init__(self,root,a):
        d=F.work(root);self.a=a;self.r=read(d/f"audit-{a}.json")
        assert self.r["status"]=="PACKED_FP16_PAYLOAD_VERIFIED" and self.r["source_sha256"]==F.PINS[a]
        self.rows={v["name"]:v for v in self.r["matrices"]}
        self.c=d/f"{a}.codes.bin";self.s=d/f"{a}.scales-fp16.bin"
        assert D.file_sha(self.c)==self.r["code_sha256"] and D.file_sha(self.s)==self.r["scale16_sha256"]
        assert self.c.stat().st_size==self.r["code_bytes"] and self.s.stat().st_size==self.r["scale16_bytes"]
    def decode(self,n):
        v=self.rows[n];lo,hi,digits=C.SPEC[self.a];base=hi-lo+1
        with self.c.open("rb") as f:f.seek(v["code_offset"]);raw=f.read(v["packed_bytes"])
        assert sha(raw)==v["code_sha256"]
        pk=np.frombuffer(raw,dtype=np.uint8).reshape(v["groups"],-1)
        assert np.all(pk.astype(np.uint16)<base**digits)
        ar=np.stack([(pk//base**j)%base for j in range(digits)],2).reshape(len(pk),-1).astype(np.int8)+lo
        assert np.all(ar[:,G:]==0) and ar[:,:G].min()>=lo and ar[:,:G].max()<=hi
        q=torch.from_numpy(ar[:,:G].copy())
        with self.s.open("rb") as f:f.seek(v["scale_offset"]);raw=f.read(v["scale16_bytes"])
        assert sha(raw)==v["scale16_sha256"]
        s=torch.from_numpy(np.frombuffer(raw,dtype="<f2").copy()).double().reshape(-1,1)
        assert s.numel()==v["groups"] and torch.isfinite(s).all() and (s>0).all()
        return (q.double()*s).float().reshape(v["shape"])
def setup(root):
    assert D.file_sha(root/"model"/"model.safetensors")==F.MODEL
    tok,model,mods=C.load(root);mods=sorted(mods,key=lambda v:v[0]);int4=Streams(root,"int4");penta=Streams(root,"pentary")
    assert len(mods)==210 and set(int4.rows)==set(penta.rows)=={n for n,_ in mods}
    assert int4.r["code_bytes"]-penta.r["code_bytes"]==16588800
    return tok,model,mods,int4,penta
def assign(mods,i,p,chosen):
    sizes=56693376
    with torch.no_grad():
        for name,m in mods:
            source=p if name in chosen else i
            v=source.rows[name];w=source.decode(name);assert w.shape==m.weight.shape
            m.weight.copy_(w);sizes+=v["packed_bytes"]+v["scale16_bytes"]
    return sizes
def tune_score(model,blocks):
    with torch.inference_mode():
        x=torch.from_numpy(blocks.copy());logits=model(input_ids=x,use_cache=False).logits[:,:-1];y=x[:,1:]
        losses=torch.nn.functional.cross_entropy(logits.reshape(-1,logits.shape[-1]),y.reshape(-1),reduction="none").reshape(len(x),-1)
        assert torch.isfinite(losses).all()
        pred=logits.argmax(-1)
        return [dict(index=j,count=len(blocks[j])-1,nll=float(losses[j].double().sum()),top1=int((pred[j]==y[j]).sum())) for j in range(len(x))]
def tune(root,start):
    assert start in range(0,210,30)
    tok,model,mods,i,p=setup(root);blocks,starts,th=tune_tokens(tok,root)
    assert assign(mods,i,p,set())==113095296
    base=tune_score(model,blocks);b=sum(v["nll"] for v in base);out=[];t0=time.monotonic()
    with torch.no_grad():
        for name,m in mods[start:start+30]:
            old=m.weight.detach().clone();m.weight.copy_(p.decode(name))
            rows=tune_score(model,blocks);m.weight.copy_(old);assert torch.equal(m.weight,old)
            saved=i.rows[name]["packed_bytes"]-p.rows[name]["packed_bytes"]
            assert saved>0 and saved%UNIT==0
            d=sum(v["nll"] for v in rows)-b
            out.append(dict(name=name,units=saved//UNIT,saved_bytes=saved,delta_nll=d,rows=rows))
            print("MATRIX_ABLATION",name,d,saved,flush=True)
    assert tune_score(model,blocks)==base,"restored baseline mismatch"
    r=dict(status="MATRIX_TUNE_BATCH_PASS",start=start,tune_token_sha256=th,tune_row_starts=starts,baseline=base,
      matrices=out,source_pins=F.PINS,scale_receipt_sha256=RECEIPT,seconds=time.monotonic()-t0,
      peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    assert r["peak_rss_kib"]<3600000
    D.write_json(work(root)/f"tune-{start:03}.json",r)
    print("MATRIX_TUNE_BATCH_PASS",start,len(out),flush=True)
def choose(rows):
    # Exact budget DP additive (single-matrix delta NLL is a proxy for combined effect).
    # Stable lexicographic tie-break for equal floating costs. Solve all budgets jointly.
    dp={0:(0.0,())}
    for r in sorted(rows,key=lambda r:r["name"]):
        n=r["name"];u=r["units"];v=r["delta_nll"];nextdp=dp.copy()
        for k,(cost,sel) in dp.items():
            l=k+u
            if l>max(BUDGETS):continue
            cand=(cost+v,sel+(n,))
            if l not in nextdp or cand<nextdp[l]:nextdp[l]=cand
        dp=nextdp
    return {f"matrix{k}":dict(proxy_delta_nll=dp[k][0],chosen=list(dp[k][1]),saved_bytes=k*UNIT) for k in BUDGETS}
def freeze(root):
    d=work(root);s=[read(d/f"tune-{n:03}.json") for n in range(0,210,30)];a=s[0]
    assert all(r["status"]=="MATRIX_TUNE_BATCH_PASS" and len(r["matrices"])==30 for r in s)
    assert all(r[k]==a[k] for r in s for k in ("tune_token_sha256","tune_row_starts","baseline","source_pins","scale_receipt_sha256"))
    rows=[v for r in s for v in r["matrices"]];names=[r["name"] for r in rows];assert len(set(names))==210
    budget={r["name"]:r["saved_bytes"] for r in rows};arms=choose(rows)
    old=read(root/"mixed-v1/selection.json");assert D.file_sha(root/"mixed-v1/selection.json")==F.SEL
    for mode,oldmode,k in (("block96","ranked3",96),("block480","ranked15",480)):
        chosen=[n for n in sorted(names) if int(n.split(".")[2]) in old["arms"][oldmode]]
        assert sum(budget[n] for n in chosen)==k*UNIT
        arms[mode]=dict(chosen=chosen,saved_bytes=k*UNIT,proxy_delta_nll=None)
    arms["int4"]=dict(chosen=[],saved_bytes=0,proxy_delta_nll=0)
    arms["reference"]=dict(chosen=None,saved_bytes=None,proxy_delta_nll=None)
    for v in arms.values():
        if v["chosen"] is not None:assert sum(budget[n] for n in v["chosen"])==v["saved_bytes"]
    r=dict(status="MATRIX_ASSIGNMENTS_FROZEN_BEFORE_FINAL_EVAL",arms=arms,ablation_rows=rows,
      tune_token_sha256=a["tune_token_sha256"],tune_row_starts=a["tune_row_starts"],baseline=a["baseline"],
      source_pins=F.PINS,scale_receipt_sha256=RECEIPT,tune_receipt_sha256=[D.file_sha(d/f"tune-{n:03}.json") for n in range(0,210,30)])
    f=d/"selection.json";D.write_json(f,r)
    print("MATRIX_SELECTION_FROZEN",D.file_sha(f),json.dumps({k:(len(v["chosen"]) if v["chosen"] is not None else None,v["saved_bytes"]) for k,v in arms.items()}))
def final_indices(n):
    old=set(np.linspace(0,n-1,64,dtype=np.int64).tolist()); prior=[]
    for i in range(64):
        j=(2*i+1)*n//128
        while j in old or j in prior:j+=1
        prior.append(j)
    excluded=old|set(prior)
    eligible=[j for j in range(n) if j not in excluded]
    ids=[eligible[(2*i+1)*len(eligible)//256] for i in range(128)]
    assert len(set(ids))==128 and not excluded.intersection(ids)
    return ids
def final_samples(tok,root):
    p=root/"mixed-v1/lambada_test_en.jsonl";assert D.file_sha(p)==F.CORPUS
    docs=[json.loads(l)["text"] for l in p.read_text(encoding="utf8").splitlines()];assert len(docs)==5153
    data=[]
    for i in final_indices(len(docs)):
        ids=tok(docs[i],add_special_tokens=False,verbose=False)["input_ids"];assert 2<=len(ids)<=512
        data.append((i,ids))
    return data,sha(json.dumps([dict(i=i,ids=v) for i,v in data],separators=(",",":"),sort_keys=True).encode())
def evaluate(root,mode,expected):
    d=work(root);f=d/"selection.json";assert D.file_sha(f)==expected
    sel=read(f);assert sel["status"]=="MATRIX_ASSIGNMENTS_FROZEN_BEFORE_FINAL_EVAL"
    target=sel["arms"][mode]["chosen"];tok,model,mods,i,p=setup(root)
    if target is None:nbytes=sum(v.numel() for v in model.parameters())*2
    else:
        nbytes=assign(mods,i,p,set(target));assert nbytes==113095296-sel["arms"][mode]["saved_bytes"]
    data,th=final_samples(tok,root);rows=[];t0=time.monotonic()
    with torch.inference_mode():
        for base in range(0,len(data),4):
            group=data[base:base+4];n=max(len(v) for _,v in group)
            ids=torch.zeros((len(group),n),dtype=torch.long);mask=torch.zeros_like(ids)
            for j,(_,v) in enumerate(group):ids[j,:len(v)]=torch.tensor(v);mask[j,:len(v)]=1
            logits=model(input_ids=ids,attention_mask=mask,use_cache=False).logits
            for j,(doc,v) in enumerate(group):
                x=logits[j,:len(v)-1];y=ids[j,1:len(v)]
                loss=torch.nn.functional.cross_entropy(x,y,reduction="none")
                assert torch.isfinite(loss).all()
                rows.append(dict(document=doc,count=len(v)-1,nll=float(loss.double().sum()),top1=int((x.argmax(-1)==y).sum())))
    count=sum(r["count"] for r in rows)
    r=dict(status="MATRIX_FINAL_EVAL_PASS",mode=mode,selection_sha256=expected,eval_token_sha256=th,
      projected_tensor_bytes=nbytes,tokens=count,perplexity=math.exp(sum(x["nll"] for x in rows)/count),
      top1=sum(x["top1"] for x in rows)/count,rows=rows,seconds=time.monotonic()-t0,
      peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    assert r["peak_rss_kib"]<3600000
    D.write_json(d/f"eval-{mode}.json",r)
    print("MATRIX_FINAL_EVAL_PASS",mode,r["perplexity"],r["top1"],nbytes,count,flush=True)
if __name__=="__main__":
    C.configure();root=Path(sys.argv[1]).resolve();mode=sys.argv[2]
    if mode.startswith("tune-"):assert len(sys.argv)==3;tune(root,int(mode[5:]))
    elif mode=="freeze":assert len(sys.argv)==3;freeze(root)
    elif mode.startswith("eval-"):assert len(sys.argv)==4;evaluate(root,mode[5:],sys.argv[3])
    else:raise ValueError(mode)

