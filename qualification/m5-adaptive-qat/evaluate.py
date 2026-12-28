"""Freeze matched train receipts then evaluate untouched heldout documents."""
import importlib.util,json,math,resource,sys,time
from pathlib import Path
import numpy as np
import torch
HERE=Path(__file__).resolve().parent
sp=importlib.util.spec_from_file_location("train",HERE/"train.py");T=importlib.util.module_from_spec(sp);sp.loader.exec_module(T)
A=T.A;C=T.C;D=T.D;F=T.F;P=T.P;sha=T.sha
ARMS=T.ARMS;MODES=("reference","fixed-init","adaptive-init","int4-init","fixed-final","adaptive-final","int4-final","prior-pentary","prior-int4")
def read(p):return json.loads(p.read_bytes())
def freeze(root):
    d=T.work(root);out={}
    for arm in ARMS:
        path=d/f"{arm}-train.json";r=read(path);assert r["status"]=="ADAPTIVE_QAT_COMPLETE_24_STEPS" and r["arm"]==arm
        assert r["selection_sha256"]==T.SEL and r["teacher_sha256"]==T.TEACHER and [v["step"] for v in r["steps"]]==list(range(24))
        assert r["learned_low_rank_parameters"]==2442240 and r["learned_scale_parameters"]==1658880
        assert r["peak_rss_kib"]<3600000 and r["changed_codes"]>0
        prev=None
        for end in range(4,25,4):
            p=d/f"{arm}-segment-{end:02}.json";seg=read(p);c=d/f"{arm}-checkpoint-{end:02}.safetensors"
            assert seg["status"]=="ADAPTIVE_QAT_SEGMENT_PASS" and seg["start"]==end-4 and seg["end"]==end
            assert seg["prior_segment_sha256"]==prev and seg["checkpoint_sha256"]==D.file_sha(c)
            assert seg["selection_sha256"]==T.SEL and seg["teacher_sha256"]==T.TEACHER
            prev=D.file_sha(p);assert r["segments"][end//4-1]["sha256"]==prev and r["steps"][end-4:end]==seg["steps"]
        for f,h in r["final_stream_sha256"].items():assert D.file_sha(d/f)==h
        assert len(r["matrices"])==210 and sum(v["groups"] for v in r["matrices"])==1658880
        assert sum(v["changed_codes"] for v in r["matrices"])==r["changed_codes"]
        out[arm]=dict(train_receipt_sha256=D.file_sha(path),final_stream_sha256=r["final_stream_sha256"],projected_tensor_bytes=r["projected_tensor_bytes"],changed_codes=r["changed_codes"])
    f=d/"trained-selection.json";D.write_json(f,dict(status="ALL_ADAPTIVE_QAT_FROZEN_BEFORE_EVAL",initial_selection_sha256=T.SEL,teacher_sha256=T.TEACHER,arms=out))
    print("ADAPTIVE_QAT_ALL_FROZEN",D.file_sha(f),json.dumps(out),flush=True)
def ids(n):
    old=set(np.linspace(0,n-1,64,dtype=np.int64).tolist());p=[]
    for i in range(64):
        j=(2*i+1)*n//128
        while j in old or j in p:j+=1
        p.append(j)
    excluded=old|set(p)|set(A.M.final_indices(n))|set(A.fresh_ids(n));assert len(excluded)==384
    eligible=[j for j in range(n) if j not in excluded]
    out=[eligible[(2*i+1)*len(eligible)//256] for i in range(128)]
    assert len(set(out))==128 and not excluded.intersection(out)
    return out
def samples(tok,root):
    p=root/"mixed-v1/lambada_test_en.jsonl";assert D.file_sha(p)==F.CORPUS
    docs=[json.loads(l)["text"] for l in p.read_text(encoding="utf8").splitlines()];assert len(docs)==5153
    data=[]
    for i in ids(len(docs)):
        x=tok(docs[i],add_special_tokens=False,verbose=False)["input_ids"];assert 2<=len(x)<=512
        data.append((i,x))
    return data,sha(json.dumps([dict(i=i,ids=v) for i,v in data],separators=(",",":"),sort_keys=True).encode())
def final_weights(root,arm,mods,sel):
    d=T.work(root);p=d/f"{arm}-train.json";assert D.file_sha(p)==sel["arms"][arm]["train_receipt_sha256"];r=read(p)
    for f,h in r["final_stream_sha256"].items():assert D.file_sha(d/f)==h
    lookup={v["name"]:v for v in r["matrices"]};assert set(lookup)=={n for n,_ in mods}
    # ratios are fixed from initial selected matrix, verify identities against the initial selection.
    init=A.work(root)/"selection.json";assert D.file_sha(init)==T.SEL
    im={v["name"]:v for v in read(init)["arms"][arm]["matrices"]}
    with torch.no_grad():
        for n,m in mods:
            v=lookup[n];rr=v["ratio"];assert rr==im[n]["ratio"]
            with (d/f"{arm}-final.codes").open("rb") as f:cb=A.check_file(f,v["code_offset"],v["code_bytes"],v["code_sha256"])
            with (d/f"{arm}-final.scales").open("rb") as f:sb=A.check_file(f,v["scale_offset"],v["scale_bytes"],v["scale_sha256"])
            if arm=="adaptive":
                with (d/f"{arm}-final.ratios").open("rb") as f:rb=A.check_file(f,v["ratio_offset"],2,v["ratio_sha256"])
                assert float(np.frombuffer(rb,dtype="<f2")[0])==rr
            if arm=="int4":
                z=np.frombuffer(cb,dtype=np.uint8).reshape(-1,32)
                ar=np.stack((z&15,z>>4),axis=2).reshape(-1,T.G).astype(np.int8)-8
            else:ar=P.decode(cb).astype(np.int8)-2
            q=torch.from_numpy(ar.copy());s=torch.from_numpy(np.frombuffer(sb,dtype="<f2").copy()).double().reshape(-1,1)
            assert torch.isfinite(s).all() and (s>0).all() and q.numel()==m.weight.numel()
            m.weight.copy_((A.vals(q,rr)*s).float().reshape_as(m.weight))
    return r["projected_tensor_bytes"]
def evaluate(root,mode,expected):
    assert mode in MODES;d=T.work(root);f=d/"trained-selection.json";assert D.file_sha(f)==expected
    sel=read(f);assert sel["status"]=="ALL_ADAPTIVE_QAT_FROZEN_BEFORE_EVAL" and sel["initial_selection_sha256"]==T.SEL
    assert D.file_sha(root/"model/model.safetensors")==F.MODEL
    tok,model,mods=C.load(root);t0=time.monotonic()
    if mode=="reference":nbytes=sum(p.numel() for p in model.parameters())*2
    elif mode.endswith("-init"):
        p=A.work(root)/"selection.json";assert D.file_sha(p)==T.SEL;nbytes=A.decode(root,mods,mode[:-5],read(p))
    elif mode.endswith("-final"):nbytes=final_weights(root,mode[:-6],mods,sel)
    else:
        a=mode[6:];assert a in ("pentary","int4");nbytes=F.decode_model(root,mods,a,16)
        if a=="pentary":nbytes-=4976640
    data,th=samples(tok,root);rows=[]
    with torch.inference_mode():
        for base in range(0,len(data),4):
            group=data[base:base+4];n=max(len(v) for _,v in group)
            x=torch.zeros((len(group),n),dtype=torch.long);mask=torch.zeros_like(x)
            for j,(_,v) in enumerate(group):x[j,:len(v)]=torch.tensor(v);mask[j,:len(v)]=1
            logits=model(input_ids=x,attention_mask=mask,use_cache=False).logits
            for j,(doc,v) in enumerate(group):
                l=logits[j,:len(v)-1];y=x[j,1:len(v)];loss=torch.nn.functional.cross_entropy(l,y,reduction="none")
                assert torch.isfinite(loss).all()
                rows.append(dict(document=doc,count=len(v)-1,nll=float(loss.double().sum()),top1=int((l.argmax(-1)==y).sum())))
    n=sum(v["count"] for v in rows);r=dict(status="ADAPTIVE_QAT_EVAL_PASS",mode=mode,trained_selection_sha256=expected,eval_token_sha256=th,tokens=n,
       projected_tensor_bytes=nbytes,perplexity=math.exp(sum(v["nll"] for v in rows)/n),top1=sum(v["top1"] for v in rows)/n,rows=rows,
       seconds=time.monotonic()-t0,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    assert r["peak_rss_kib"]<3600000;D.write_json(d/f"eval-{mode}.json",r)
    print("ADAPTIVE_QAT_EVAL_PASS",mode,r["perplexity"],r["top1"],nbytes,n,flush=True)
if __name__=="__main__":
    C.configure();root=Path(sys.argv[1]).resolve()
    if sys.argv[2]=="freeze":assert len(sys.argv)==3;freeze(root)
    else:assert len(sys.argv)==4;evaluate(root,sys.argv[2],sys.argv[3])

