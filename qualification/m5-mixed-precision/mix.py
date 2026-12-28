"""Matched block precision sensitivity; no training, no GPU or raw data export."""
import importlib.util
import json
import math
from pathlib import Path
import re
import sys
import numpy as np
import pyarrow.parquet as pq
import torch
from safetensors.torch import load_file

HERE=Path(__file__).resolve().parent
def local(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
Q=local(HERE.parent/"m5-code-qat/qat.py","qat")
D=Q.D;C=Q.C
assert D.file_sha(HERE.parent/"m5-code-qat/qat.py")=="2bc938756ee3c9bf7741c6d90f0918ff305666524966b3ef3a712661fc088c74"
sha=C.sha
G=64
def work(root):return root/"mixed-v1"

def tune_blocks(tok,root):
    rows=pq.read_table(root/"calibration-v1/train.parquet",columns=["text"])["text"].to_pylist()
    prior=[]
    for f in ("calibration-v1/moments-receipt.json","distill-v1/teacher-receipt.json","qat-v3/teacher-receipt.json"):
        prior+=json.loads((root/f).read_bytes())["train_row_starts"]
    candidates=np.linspace(0,len(rows)-64,201,dtype=np.int64).tolist()
    eligible=[i for i in candidates if all(abs(i-j)>=64 for j in prior)]
    assert len(eligible)>=8
    starts=[eligible[i] for i in np.linspace(0,len(eligible)-1,8,dtype=np.int64)]
    assert all(b-a>=64 for a,b in zip(starts,starts[1:]))
    blocks=[]
    for i in starts:
        ids=tok("\n".join(rows[i:i+64]),add_special_tokens=False,verbose=False)["input_ids"]
        assert len(ids)>=128;blocks.append(ids[:128])
    return np.array(blocks,dtype="<i8"),starts

def load_sources(root,mods):
    result={};pins={};storage={}
    for a in ("int4","pentary"):
        p=root/"qat-v3"/(a+"-qat.safetensors")
        r=json.loads((root/"qat-v3"/(a+"-train.json")).read_bytes())
        assert D.file_sha(p)==r["final_sha256"]
        pins[a]=r["final_sha256"]
        stats={v["name"]:v for v in r["matrices"]}
        source=load_file(str(p),device="cpu")
        assert set(source)=={name+"."+k for name,_ in mods for k in ("q","s")}
        dec={};sizes=[0]*30
        for name,m in mods:
            q,s=source[name+".q"],source[name+".s"]
            assert q.shape==m.weight.shape and q.min()>=C.SPEC[a][0] and q.max()<=C.SPEC[a][1]
            assert torch.isfinite(s).all() and (s>0).all()
            assert sha(s.numpy().astype("<f8").tobytes())==stats[name]["scale_sha256"]
            dec[name]=(q.reshape(q.shape[0],-1,G).double()*s).float().reshape_as(q)
            layer=int(name.split(".")[2]);sizes[layer]+=stats[name]["packed_bytes"]+s.numel()*8
        result[a]=dec;storage[a]=sizes
        del source
    assert all(i>p for i,p in zip(storage["int4"],storage["pentary"]))
    return result,pins,storage

def assign(mods,dec,pentary_layers,only=None):
    with torch.no_grad():
        for n,m in mods:
            layer=int(n.split(".")[2])
            if only is None or layer==only:
                m.weight.copy_(dec["pentary" if layer in pentary_layers else "int4"][n])

def score(model,blocks):
    rows=[]
    with torch.inference_mode():
        for i,b in enumerate(blocks):
            x=torch.from_numpy(b.copy()).view(1,-1)
            logits=model(input_ids=x,use_cache=False).logits[0,:-1];y=x[0,1:]
            loss=torch.nn.functional.cross_entropy(logits,y,reduction="none")
            assert torch.isfinite(loss).all()
            rows.append(dict(index=i,count=127,nll=float(loss.double().sum()),top1=int((logits.argmax(-1)==y).sum())))
    return rows

def tune(root,start):
    assert start in (0,10,20)
    tok,model,mods=C.load(root);blocks,starts=tune_blocks(tok,root)
    dec,pins,storage=load_sources(root,mods)
    assign(mods,dec,set());base=score(model,blocks)
    b=sum(x["nll"] for x in base)
    rows=[]
    for layer in range(start,start+10):
        assign(mods,dec,{layer},only=layer);v=score(model,blocks)
        delta=sum(x["nll"] for x in v)-b
        saved=storage["int4"][layer]-storage["pentary"][layer]
        rows.append(dict(layer=layer,rows=v,delta_nll=delta,saved_bytes=saved,score=delta/(1016*saved)))
        assign(mods,dec,set(),only=layer)
        print("SENSITIVITY",layer,delta,saved,flush=True)
    assert score(model,blocks)==base
    D.write_json(work(root)/f"tune-{start:02}.json",dict(status="TUNE_BLOCK_ABLATIONS_COMPLETE",start=start,
        tune_token_sha256=sha(blocks.tobytes()),tune_row_starts=starts,model_pins=pins,storage=storage,baseline=base,ablations=rows))
    print("TUNE_BATCH_COMPLETE",start)

def freeze(root):
    d=work(root);s=[json.loads((d/f"tune-{i:02}.json").read_bytes()) for i in (0,10,20)]
    a=s[0]
    assert all(r[k]==a[k] for r in s for k in ("tune_token_sha256","tune_row_starts","model_pins","storage","baseline"))
    rows=[v for r in s for v in r["ablations"]];assert sorted(v["layer"] for v in rows)==list(range(30))
    rank=[v["layer"] for v in sorted(rows,key=lambda v:(v["score"],v["layer"]))]
    arms={"reference":None,"int4":[],**{f"ranked{n}":rank[:n] for n in (3,8,15,22,30)},
          "uniform15":list(range(0,30,2)),"worst15":rank[-15:]}
    record=dict(status="SELECTION_FROZEN_BEFORE_HELDOUT_EVALUATION",ranking=rank,arms=arms,
      tune_token_sha256=a["tune_token_sha256"],tune_row_starts=a["tune_row_starts"],model_pins=a["model_pins"],
      storage=a["storage"],baseline=a["baseline"],ablations=rows,tune_receipt_sha256=[D.file_sha(d/f"tune-{i:02}.json") for i in (0,10,20)])
    p=d/"selection.json";D.write_json(p,record)
    print("SELECTION_FROZEN",json.dumps(dict(rank=rank,sha256=D.file_sha(p))))

def final_samples(tok,root):
    d=work(root);pin=json.loads((d/"eval-pins.json").read_bytes());p=d/pin["file"]
    assert D.file_sha(p)==pin["sha256"] and p.stat().st_size==pin["size"]
    docs=[json.loads(line)["text"] for line in p.read_text(encoding="utf8").splitlines()]
    assert len(docs)==5153
    starts=np.linspace(0,len(docs)-1,64,dtype=np.int64).tolist()
    out=[];canonical=[]
    for i in starts:
        text=docs[i]
        t=tok(text,add_special_tokens=False,return_offsets_mapping=True,verbose=False)
        ids=t["input_ids"];offsets=t["offset_mapping"]
        assert 2<=len(ids)<=512 and len(ids)==len(offsets)
        last=re.search(r"\S+\s*$",text);assert last
        suffix=[j for j,(a,b) in enumerate(offsets) if b>last.start() and j>0]
        assert suffix and suffix==list(range(suffix[0],len(ids)))
        out.append((i,ids,suffix))
        canonical.append(dict(i=i,ids=ids,suffix=suffix))
    return out,sha(json.dumps(canonical,separators=(",",":"),sort_keys=True).encode())

def evaluate(root,mode):
    d=work(root);f=d/"selection.json";selection=json.loads(f.read_bytes())
    assert selection["status"]=="SELECTION_FROZEN_BEFORE_HELDOUT_EVALUATION"
    assert mode in selection["arms"]
    tok,model,mods=C.load(root);target=selection["arms"][mode]
    storage=selection["storage"];pins=selection["model_pins"]
    if target is not None:
        dec,pi,st=load_sources(root,mods);assert pi==pins and st==storage
        assign(mods,dec,set(target));del dec
        nbytes=56693376+sum(storage["pentary" if i in target else "int4"][i] for i in range(30))
    else:nbytes=sum(p.numel() for p in model.parameters())*2
    samples,tokhash=final_samples(tok,root)
    rows=[]
    with torch.inference_mode():
        for base in range(0,len(samples),4):
            group=samples[base:base+4];n=max(len(x[1]) for x in group)
            ids=torch.zeros((len(group),n),dtype=torch.long);mask=torch.zeros_like(ids)
            for j,(_,v,_) in enumerate(group):
                ids[j,:len(v)]=torch.tensor(v);mask[j,:len(v)]=1
            logits=model(input_ids=ids,attention_mask=mask,use_cache=False).logits
            for j,(doc,v,suffix) in enumerate(group):
                x=logits[j,:len(v)-1];y=ids[j,1:len(v)]
                loss=torch.nn.functional.cross_entropy(x,y,reduction="none")
                assert torch.isfinite(loss).all()
                pred=x.argmax(-1)
                indices=torch.tensor([p-1 for p in suffix])
                rows.append(dict(document=doc,count=len(v)-1,nll=float(loss.double().sum()),
                    top1=int((pred==y).sum()),suffix_count=len(suffix),suffix_exact=int(torch.equal(pred[indices],y[indices]))))
    count=sum(r["count"] for r in rows);ppl=math.exp(sum(r["nll"] for r in rows)/count)
    record=dict(mode=mode,selection_sha256=D.file_sha(f),eval_token_sha256=tokhash,projected_tensor_bytes=nbytes,
        pentary_layers=target,tokens=count,perplexity=ppl,top1=sum(r["top1"] for r in rows)/count,
        suffix_accuracy=sum(r["suffix_exact"] for r in rows)/len(rows),rows=rows)
    D.write_json(d/("eval-"+mode+".json"),record)
    print("MIX_FINAL_EVAL_COMPLETE",mode,ppl,record["top1"],record["suffix_accuracy"],nbytes,count)

if __name__=="__main__":
    C.configure();assert len(sys.argv)==3
    root=Path(sys.argv[1]).resolve();mode=sys.argv[2]
    if mode.startswith("tune-"):tune(root,int(mode[5:]))
    elif mode=="freeze":freeze(root)
    elif mode.startswith("eval-"):evaluate(root,mode[5:])
    else:raise ValueError("mode")
