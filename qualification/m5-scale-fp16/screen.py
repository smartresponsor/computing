"""M5 frozen-scale precision screen: CPU only, no training or GPU."""
import importlib.util,json,math,sys,resource,time,hashlib
from pathlib import Path
import numpy as np
import torch
from safetensors import safe_open

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("mixed",HERE.parent/"m5-mixed-precision/mix.py")
M=importlib.util.module_from_spec(spec);spec.loader.exec_module(M)
D=M.D; C=M.C; Q=M.Q; sha=C.sha
G=64
PINS={"ternary":"5efc837bd3b50b8a193f2523a5d9c75624a6935d13c88bb1d7bfc5ad066383a5",
"pentary":"8d231a9c45c5d64343c75858adc8524af4375f21058476756de051312d7fd379",
"int4":"1c393d15398241bd59ae43ad2643bb04fb3ec7001a5a1c82a861bfb76c021d14"}
SEL="3060a5ca63a657784a37a75e1f00471dc75d38c1cc428fd9469310caec5f0d07"
CORPUS="4aa8d02cd17c719165fc8a7887fddd641f43fcafa4b1c806ca8abc31fabdb226"
MODEL="80521b40281d6ce74e35c9282c22539e75aa0ac8578892b2a59955ef78d55da1"
assert D.file_sha(HERE.parent/"m5-mixed-precision/mix.py")=="ba4a424bc4973baf8543976154b9eade5157e4d81a80248d2adc791175958a71"
def work(root): return root/"scale-fp16-v1"
def read(p): return json.loads(p.read_bytes())
def pins(root,a):
    p=root/"qat-v3"/f"{a}-qat.safetensors"
    r=read(root/"qat-v3"/f"{a}-train.json")
    assert D.file_sha(p)==r["final_sha256"]==PINS[a]
    return p,{v["name"]:v for v in r["matrices"]}
def checked_scale(s):
    assert s.dtype==torch.float64 and torch.isfinite(s).all() and (s>0).all()
    half=s.to(torch.float16)
    assert torch.isfinite(half).all() and (half>0).all(), "FP16 underflow/overflow"
    # Check actual little-endian serialization round trip and exact payload length.
    raw=half.numpy().astype("<f2",copy=False).tobytes()
    assert len(raw)==s.numel()*2
    recovered=torch.from_numpy(np.frombuffer(raw,dtype="<f2").copy()).to(torch.float64)
    assert torch.equal(recovered.reshape_as(s),half.double())
    return recovered.reshape_as(s),raw

def pack(q,a):
    lo,hi,digits=C.SPEC[a];base=hi-lo+1
    arr=q.numpy().reshape(-1,G);assert arr.min()>=lo and arr.max()<=hi
    cv=np.pad(arr-lo,((0,0),(0,(-G)%digits)),constant_values=-lo)
    packed=(cv.reshape(len(cv),-1,digits).astype(np.uint16)*np.array([base**j for j in range(digits)],dtype=np.uint16)).sum(2).astype(np.uint8)
    u=np.stack([(packed//base**j)%base for j in range(digits)],2).reshape(len(cv),-1).astype(np.int16)+lo
    assert np.array_equal(u[:,:G],arr) and np.all(u[:,G:]==0) and np.all(packed.astype(np.uint16)<base**digits)
    return packed.tobytes()
def audit(root,a):
    d=work(root);p,stats=pins(root,a);rows=[];start=time.monotonic()
    qout=d/f"{a}.codes.bin";sout=d/f"{a}.scales-fp16.bin"
    with safe_open(str(p),framework="pt",device="cpu") as f,qout.open("xb") as qf,sout.open("xb") as sf:
        assert set(f.keys())=={n+"."+k for n in stats for k in ("q","s")}
        for n in sorted(stats):
            q,s=f.get_tensor(n+".q"),f.get_tensor(n+".s")
            v=stats[n]
            assert q.dtype==torch.int8 and q.numel()==v["elements"] and s.numel()==v["groups"]
            assert sha(s.numpy().astype("<f8").tobytes())==v["scale_sha256"]
            pb=pack(q,a);assert len(pb)==v["packed_bytes"] and sha(pb)==v["packed_sha256"]
            sh,sb=checked_scale(s)
            err=(sh-s).abs()/s
            row=dict(name=n,shape=list(q.shape),groups=s.numel(),code_offset=qf.tell(),packed_bytes=len(pb),
              code_sha256=sha(pb),scale_offset=sf.tell(),scale16_bytes=len(sb),scale16_sha256=sha(sb),
              scale64_sha256=v["scale_sha256"],scale_min=float(s.min()),scale_max=float(s.max()),
              scale_changed=int((sh!=s).sum()),max_rel_scale_error=float(err.max()))
            qf.write(pb);sf.write(sb);rows.append(row)
    nb=qout.stat().st_size;ns=sout.stat().st_size
    assert len(rows)==210 and sum(x["groups"] for x in rows)==1658880 and ns==3317760
    assert nb==sum(x["packed_bytes"] for x in rows)
    # Independently read physical streams by offset and compare to original frozen per-matrix digests.
    with qout.open("rb") as qf,sout.open("rb") as sf:
        for r in rows:
            assert qf.tell()==r["code_offset"] and sf.tell()==r["scale_offset"]
            assert sha(qf.read(r["packed_bytes"]))==r["code_sha256"]
            assert sha(sf.read(r["scale16_bytes"]))==r["scale16_sha256"]
        assert not qf.read(1) and not sf.read(1)
    out=dict(status="PACKED_FP16_PAYLOAD_VERIFIED",alphabet=a,source_sha256=PINS[a],code_sha256=D.file_sha(qout),
      scale16_sha256=D.file_sha(sout),code_bytes=nb,scale16_bytes=ns,groups=1658880,
      scale64_bytes=13271040,scale_changed=sum(x["scale_changed"] for x in rows),
      max_rel_scale_error=max(x["max_rel_scale_error"] for x in rows),matrices=rows,seconds=time.monotonic()-start)
    D.write_json(d/f"audit-{a}.json",out)
    print("AUDIT_PASS",a,nb,ns,out["max_rel_scale_error"],flush=True)

def assignments(root,arm):
    p=root/"mixed-v1"/"selection.json";assert D.file_sha(p)==SEL
    s=read(p)
    if arm in PINS:return [arm]*30
    assert arm in ("ranked3","ranked15")
    return ["pentary" if i in s["arms"][arm] else "int4" for i in range(30)]
def decode_model(root,mods,arm,bits):
    a=assignments(root,arm)
    # Read original exact checkpoint; for FP16 reconstruct via the verified physical scale stream.
    audits={x:read(work(root)/f"audit-{x}.json") for x in set(a)}
    assert all(v["status"]=="PACKED_FP16_PAYLOAD_VERIFIED" and v["source_sha256"]==PINS[x] for x,v in audits.items())
    sizes=56693376; assigned=0
    with torch.no_grad():
        for x in sorted(set(a)):
            p,stats=pins(root,x);r={v["name"]:v for v in audits[x]["matrices"]}
            sfp=work(root)/f"{x}.scales-fp16.bin"
            assert D.file_sha(sfp)==audits[x]["scale16_sha256"]
            with safe_open(str(p),framework="pt",device="cpu") as f,sfp.open("rb") as sf:
                for n,m in mods:
                    if a[int(n.split(".")[2])]!=x: continue
                    q,s=f.get_tensor(n+".q"),f.get_tensor(n+".s")
                    v=r[n];assert sha(s.numpy().astype("<f8").tobytes())==v["scale64_sha256"]
                    if bits==16:
                        sf.seek(v["scale_offset"]);raw=sf.read(v["scale16_bytes"])
                        assert sha(raw)==v["scale16_sha256"]
                        z=torch.from_numpy(np.frombuffer(raw,dtype="<f2").copy()).double().reshape_as(s)
                        assert torch.equal(z,s.half().double())
                    else:z=s
                    assert q.shape==m.weight.shape
                    m.weight.copy_((q.reshape(q.shape[0],-1,G).double()*z).float().reshape_as(q))
                    sizes+=v["packed_bytes"]+s.numel()*(bits//8);assigned+=1
    assert assigned==210
    return sizes
def samples(tok,root):
    p=root/"mixed-v1"/"lambada_test_en.jsonl";assert p.stat().st_size==1819752 and D.file_sha(p)==CORPUS
    docs=[json.loads(l)["text"] for l in p.read_text(encoding="utf8").splitlines()];assert len(docs)==5153
    old=set(np.linspace(0,len(docs)-1,64,dtype=np.int64).tolist())
    ix=[]
    for i in range(64):
        j=(2*i+1)*len(docs)//128
        while j in old or j in ix:j+=1
        assert j<len(docs);ix.append(j)
    assert len(set(ix))==64 and not old.intersection(ix)
    out=[];tokens=[]
    for i in ix:
        v=tok(docs[i],add_special_tokens=False,verbose=False)["input_ids"];assert 2<=len(v)<=512
        out.append((i,v));tokens.append(dict(i=i,ids=v))
    return out,sha(json.dumps(tokens,separators=(",",":"),sort_keys=True).encode())
def evaluate(root,mode):
    d=work(root);start=time.monotonic()
    assert D.file_sha(root/"model"/"model.safetensors")==MODEL
    tok,model,mods=C.load(root)
    if mode=="reference":nbytes=sum(p.numel() for p in model.parameters())*2
    else:
        arm,b=mode.rsplit("-",1);bits=int(b);assert bits in (16,64)
        nbytes=decode_model(root,mods,arm,bits)
    rows=[];data,th=samples(tok,root)
    with torch.inference_mode():
        for base in range(0,len(data),4):
            group=data[base:base+4];n=max(len(x[1]) for x in group)
            ids=torch.zeros((len(group),n),dtype=torch.long);mask=torch.zeros_like(ids)
            for j,(_,v) in enumerate(group):ids[j,:len(v)]=torch.tensor(v);mask[j,:len(v)]=1
            logits=model(input_ids=ids,attention_mask=mask,use_cache=False).logits
            for j,(doc,v) in enumerate(group):
                x=logits[j,:len(v)-1];y=ids[j,1:len(v)]
                l=torch.nn.functional.cross_entropy(x,y,reduction="none")
                assert torch.isfinite(l).all()
                rows.append(dict(document=doc,count=len(v)-1,nll=float(l.double().sum()),top1=int((x.argmax(-1)==y).sum())))
    n=sum(r["count"] for r in rows);ppl=math.exp(sum(r["nll"] for r in rows)/n)
    r=dict(status="CPU_SCALE_SCREEN_PASS",mode=mode,eval_token_sha256=th,source_pins=PINS,selection_sha256=SEL,
      projected_tensor_bytes=nbytes,tokens=n,perplexity=ppl,top1=sum(r["top1"] for r in rows)/n,rows=rows,
      seconds=time.monotonic()-start,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    assert r["peak_rss_kib"]<3600000
    D.write_json(d/f"eval-{mode}.json",r);print("SCALE_SCREEN_PASS",mode,ppl,r["top1"],nbytes,n,flush=True)

if __name__=="__main__":
    C.configure();assert len(sys.argv)==3
    root=Path(sys.argv[1]).resolve();mode=sys.argv[2]
    if mode.startswith("audit-"):audit(root,mode[6:])
    elif mode.startswith("eval-"):evaluate(root,mode[5:])
    else:raise ValueError(mode)

