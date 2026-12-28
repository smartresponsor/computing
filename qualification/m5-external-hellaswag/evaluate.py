"""Frozen HellaSwag independent local-training validation; CPU only."""
import importlib.util,json,math,re,resource,sys,time
from pathlib import Path
import numpy as np
import torch
import pyarrow.parquet as pq
HERE=Path(__file__).resolve().parent
def local(p,n):
    s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
Q=local(HERE.parent/"m5-qat-lower-lr/curve.py","q72")
E=Q.E;T=Q.T;D=Q.D;F=Q.F;C=Q.C
assert D.file_sha(HERE.parent/"m5-qat-lower-lr/curve.py")=="49e7220dee636dfb3268d32bb708f18a6189ef61d595e1ec86bc8de2a956df67"
DATA="899813071e1e95efafec90f856e1987d2150fa4d020fc005df6962c259f660cd"
CARD="cfe6e26e7e936a447a12f7eee50f2bffb0355c3b97459496d8c7296f65c5b353"
PIN72="44e16e02399688cb81d438f78566f8adc90240be31b5d63e93bf6f010d31e279"
PIN48="a371b9cf1ca89e6640715893de03ca0bb96a518292af76265d98c5977a8e65e8"
PIN24="5372f748761158db74bccb8e02bfa7fb9f6b0b6a35549195110d2328f2bb9a5d"
MODES=("reference","fixed-48","adaptive-48","int4-48","fixed-72","adaptive-72","int4-72","int4-24","prior-int4")
def work(root):return root/"hellaswag-frozen-v1"
def read(p):return json.loads(p.read_bytes())
def clean(t):
    t=t.strip().replace(" [title]",". ")
    t=re.sub(r"\[.*?\]","",t)
    return re.sub(r"\s+"," ",t).strip()
def prepare(root):
    d=work(root);assert D.file_sha(d/"validation.parquet")==DATA and D.file_sha(d/"README.md")==CARD
    assert D.file_sha(root/"model/model.safetensors")==F.MODEL
    tok,_,_=C.load(root)
    rows=pq.read_table(d/"validation.parquet").to_pylist();assert len(rows)==10042
    samples=[] # dataset ind is not globally unique; use pinned parquet row ordinal
    for i in range(128):
        row=(2*i+1)*len(rows)//256;r=rows[row]
        ctx=clean(r["activity_label"]+": "+r["ctx_a"]+" "+r["ctx_b"].capitalize())
        ends=[clean(x) for x in r["endings"]];label=int(r["label"]);assert len(ends)==4 and 0<=label<4
        p=tok(ctx,add_special_tokens=False,verbose=False)["input_ids"]
        full=[tok(ctx+" "+x,add_special_tokens=False,verbose=False)["input_ids"] for x in ends]
        # Keep common context token prefix, even at a tokenizer boundary.
        k=len(p)
        while k and any(v[:k]!=p[:k] for v in full):k-=1
        assert k>=1 and len(p)-k<=1 and all(k<len(v)<=512 for v in full)
        samples.append(dict(row=row,ind=r["ind"],label=label,prefix=k,context_tokens=len(p),choices=full,char_lengths=[len(x) for x in ends]))
    p=d/"samples.json";assert not p.exists();D.write_json(p,dict(status="FROZEN_HOLDOUT",source_revision="218ec52e09a7e7462a5400043bb9a69a41d06b76",parquet_sha256=DATA,dataset_card_sha256=CARD,rows=samples))
    print("FROZEN_HOLDOUT",D.file_sha(p),"choices",len(samples)*4,"tokens",sum(sum(len(v)-r["prefix"] for v in r["choices"]) for r in samples),flush=True)
def load_mode(root,mode):
    assert D.file_sha(root/"model/model.safetensors")==F.MODEL
    tok,model,mods=C.load(root)
    if mode=="reference":size=sum(p.numel() for p in model.parameters())*2
    elif mode=="prior-int4":size=F.decode_model(root,mods,"int4",16)
    else:
        arm,step=mode.rsplit("-",1)
        w,pin={"72":(Q.work,PIN72),"48":(Q.P.work,PIN48),"24":(T.work,PIN24)}[step]
        p=w(root)/"trained-selection.json";assert D.file_sha(p)==pin
        T.work=w;size=E.final_weights(root,arm,mods,read(p))
    return model,size
def evaluate(root,mode,start,pin):
    assert mode in MODES and start in (0,32,64,96)
    d=work(root);path=d/"samples.json";assert D.file_sha(path)==pin
    receipt=d/f"{mode}-{start:03}.json";assert not receipt.exists()
    ss=read(path);assert ss["status"]=="FROZEN_HOLDOUT" and ss["parquet_sha256"]==DATA and len(ss["rows"])==128
    t=time.monotonic();model,size=load_mode(root,mode);out=[]
    with torch.inference_mode():
        for r in ss["rows"][start:start+32]:
            vv=r["choices"];k=r["prefix"];n=max(map(len,vv))
            x=torch.zeros((4,n),dtype=torch.long);mask=torch.zeros_like(x)
            for j,v in enumerate(vv):x[j,:len(v)]=torch.tensor(v);mask[j,:len(v)]=1
            logits=model(input_ids=x,attention_mask=mask,use_cache=False).logits
            nll=[];counts=[];top=[]
            for j,v in enumerate(vv):
                log=logits[j,k-1:len(v)-1];y=x[j,k:len(v)]
                loss=torch.nn.functional.cross_entropy(log,y,reduction="none")
                assert torch.isfinite(loss).all()
                nll.append(float(loss.double().sum()));counts.append(len(v)-k);top.append(int((log.argmax(-1)==y).sum()))
            label=r["label"];norm=[a/b for a,b in zip(nll,counts)]
            out.append(dict(row=r["row"],ind=r["ind"],label=label,nll=nll,count=counts,top1=top,raw_prediction=int(np.argmin(nll)),norm_prediction=int(np.argmin(norm))))
            del logits,loss,log
    rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss;assert rss<3600000
    D.write_json(receipt,dict(status="HELLASWAG_SEGMENT_PASS",mode=mode,start=start,samples_sha256=pin,rows=out,projected_tensor_bytes=size,seconds=time.monotonic()-t,peak_rss_kib=rss))
    print("HELLASWAG_SEGMENT_PASS",mode,start,len(out),D.file_sha(receipt),flush=True)
if __name__=="__main__":
    C.configure();root=Path(sys.argv[1]).resolve();action=sys.argv[2]
    if action=="prepare":prepare(root)
    else:
        assert action=="eval";evaluate(root,sys.argv[3],int(sys.argv[4]),sys.argv[5])
