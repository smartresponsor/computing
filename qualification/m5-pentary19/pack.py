"""Canonical 64-symbol base5 19-byte packing; frozen model payloads, no inference."""
import hashlib,json,sys,math,os
from pathlib import Path
import numpy as np
G=64; OLD=22; NEW=19
SEL="2909016eaffd4efbc823a3df94de085835df07916211f043f745047c44ad630b"
ROOT=Path(__file__).resolve().parent
def sha(b):return hashlib.sha256(b).hexdigest()
def digest(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1<<20),b""):h.update(b)
    return h.hexdigest()
def read(p):return json.loads(p.read_bytes())
def write(p,r):
    with p.open("x") as f:f.write(json.dumps(r,indent=2,sort_keys=True)+"\n")
def old_decode(raw):
    a=np.frombuffer(raw,dtype=np.uint8).reshape(-1,OLD)
    if np.any(a>=125) or np.any((a[:,-1]<60)|(a[:,-1]>64)):raise ValueError("old noncanonical group")
    ds=np.stack((a%5,(a//5)%5,a//25),2).reshape(len(a),-1)
    assert np.all(ds[:,G:]==2)
    return ds[:,:G].copy()
def encode(ds):
    if ds.ndim!=2 or ds.shape[1]!=G or ds.dtype!=np.uint8 or np.any(ds>4):raise ValueError("invalid digits")
    out=np.empty((len(ds),NEW),dtype=np.uint8)
    for a,b,o,w in [(0,27,0,8),(27,54,8,8),(54,64,16,3)]:
        powers=np.array([5**i for i in range(b-a)],dtype=np.uint64)
        val=(ds[:,a:b].astype(np.uint64)*powers).sum(1,dtype=np.uint64)
        assert np.all(val<5**(b-a))
        val=val.astype("<u8",copy=False).view(np.uint8).reshape(len(ds),8)
        out[:,o:o+w]=val[:,:w]
    return out.tobytes()
def decode(raw):
    a=np.frombuffer(raw,dtype=np.uint8).reshape(-1,NEW)
    out=np.empty((len(a),G),dtype=np.uint8)
    for s,e,o,w in [(0,27,0,8),(27,54,8,8),(54,64,16,3)]:
        val=np.zeros((len(a),8),dtype=np.uint8);val[:,:w]=a[:,o:o+w]
        v=val.view("<u8").reshape(-1)
        if np.any(v>=5**(e-s)):raise ValueError("dense noncanonical group")
        for j in range(s,e):out[:,j]=v%5;v//=5
        assert np.all(v==0)
    return out
def fixture():
    a=np.tile(np.arange(5,dtype=np.uint8)[:,None],(1,G))
    a=np.concatenate([a,np.eye(G,dtype=np.uint8),4*np.eye(G,dtype=np.uint8),np.random.default_rng(20261228).integers(0,5,(4096,G),dtype=np.uint8)],0)
    assert np.array_equal(decode(encode(a)),a)
    for o,w,v in [(0,8,5**27),(8,8,5**27),(16,3,5**10)]:
        b=bytearray(NEW);b[o:o+w]=v.to_bytes(w,"little")
        try:decode(bytes(b))
        except ValueError:pass
        else:raise AssertionError("accepted invalid dense chunk")
    for last in (59,65,125,255):
        b=bytearray(OLD);b[-1]=last
        try:old_decode(bytes(b))
        except ValueError:pass
        else:raise AssertionError("accepted invalid old tail")
    assert (5**64-1).bit_length()==149 and math.ceil(149/8)==NEW
    print("DENSE_PACK_FIXTURES_PASS",len(a),flush=True)
def verify_streams(root,a):
    d=root/"scale-fp16-v1";r=read(d/f"audit-{a}.json")
    assert r["status"]=="PACKED_FP16_PAYLOAD_VERIFIED"
    c=d/f"{a}.codes.bin";s=d/f"{a}.scales-fp16.bin"
    assert c.stat().st_size==r["code_bytes"] and digest(c)==r["code_sha256"]
    assert s.stat().st_size==r["scale16_bytes"] and digest(s)==r["scale16_sha256"]
    return c,s,r
def run(root):
    fixture();out=root/"packing19-v1"
    c,s,r=verify_streams(root,"pentary");ic,isf,ir=verify_streams(root,"int4")
    assert digest(ROOT.parent/"m5-scale-fp16/receipt.json")=="666d5176c23dcf7d354b3a2e2c9a19eafc62d671d90aee593abc6ba08c2c416f"
    selp=root/"matrix-fp16-v1/selection.json";assert digest(selp)==SEL;sel=read(selp)
    assert sel["status"]=="MATRIX_ASSIGNMENTS_FROZEN_BEFORE_FINAL_EVAL"
    new=out/"pentary.codes19.bin";rows=[];code_groups=0
    with c.open("rb") as cf,new.open("xb") as nf:
        for v in r["matrices"]:
            assert cf.tell()==v["code_offset"]
            raw=cf.read(v["packed_bytes"]);assert sha(raw)==v["code_sha256"]
            ds=old_decode(raw);assert len(ds)==v["groups"]
            packed=encode(ds);decoded=decode(packed)
            assert np.array_equal(ds,decoded)
            # Independent Python integer Horner check boundary groups.
            for idx in {0,len(ds)//2,len(ds)-1}:
                k=0
                for o,lo,hi,w in [(0,0,27,8),(8,27,54,8),(16,54,64,3)]:
                    k=int.from_bytes(packed[idx*NEW+o:idx*NEW+o+w],"little")
                    want=sum(int(ds[idx,j])*5**(j-lo) for j in range(lo,hi))
                    assert k==want
            assert len(packed)==v["groups"]*NEW
            rows.append(dict(name=v["name"],groups=v["groups"],old_code_sha256=v["code_sha256"],new_code_offset=nf.tell(),
              new_code_bytes=len(packed),new_code_sha256=sha(packed),digit_sha256=sha(ds.tobytes()),
              scale16_sha256=v["scale16_sha256"],scale16_bytes=v["scale16_bytes"]))
            nf.write(packed);code_groups+=len(ds)
        assert not cf.read(1)
    assert len(rows)==210 and code_groups==1658880 and new.stat().st_size==code_groups*NEW
    with new.open("rb") as nf:
        for v in rows:
            assert nf.tell()==v["new_code_offset"]
            assert sha(nf.read(v["new_code_bytes"]))==v["new_code_sha256"]
        assert not nf.read(1)
    # Unchanged scale file, not duplicated for the pure pentary arm. Actual mixed streams for frozen matrix32 only.
    pmap={v["name"]:v for v in rows};im={v["name"]:v for v in ir["matrices"]};pm={v["name"]:v for v in r["matrices"]}
    assert set(pmap)==set(im)==set(pm)
    chosen=set(sel["arms"]["matrix32"]["chosen"]);assert len(chosen)==18
    mixc=out/"matrix32.codes-mixed19.bin";mixs=out/"matrix32.scales-fp16.bin";mixrows=[]
    with new.open("rb") as ncf,ic.open("rb") as icf,s.open("rb") as psf,isf.open("rb") as isfh,mixc.open("xb") as mcf,mixs.open("xb") as msf:
        for n in sorted(im):
            if n in chosen:
                v=pmap[n];sv=pm[n];source=ncf;scsource=psf;offset=v["new_code_offset"];size=v["new_code_bytes"];expected=v["new_code_sha256"];kind="pentary19"
            else:
                sv=im[n];source=icf;scsource=isfh;offset=sv["code_offset"];size=sv["packed_bytes"];expected=sv["code_sha256"];kind="int4"
            source.seek(offset);raw=source.read(size);assert sha(raw)==expected
            scsource.seek(sv["scale_offset"]);sb=scsource.read(sv["scale16_bytes"]);assert sha(sb)==sv["scale16_sha256"]
            mixrows.append(dict(name=n,kind=kind,groups=sv["groups"],code_offset=mcf.tell(),code_bytes=len(raw),code_sha256=expected,
              scale_offset=msf.tell(),scale_bytes=len(sb),scale_sha256=sha(sb)))
            mcf.write(raw);msf.write(sb)
    with mixc.open("rb") as cf,mixs.open("rb") as sf:
        for v in mixrows:
            assert cf.tell()==v["code_offset"] and sf.tell()==v["scale_offset"]
            assert sha(cf.read(v["code_bytes"]))==v["code_sha256"] and sha(sf.read(v["scale_bytes"]))==v["scale_sha256"]
        assert not cf.read(1) and not sf.read(1)
    assert mixs.stat().st_size==3317760
    base=113095296;arms={}
    for a,v in sel["arms"].items():
        if v["chosen"] is None:continue
        ch=v["chosen"];g=sum(pmap[n]["groups"] for n in ch)
        extra=3*g
        arms[a]=dict(pentary_matrices=len(ch),pentary_groups=g,old_projected_bytes=base-v["saved_bytes"],
           new_projected_bytes=base-v["saved_bytes"]-extra,extra_bytes_saved=extra,
           total_saved_vs_int4=v["saved_bytes"]+extra)
    assert mixc.stat().st_size+mixs.stat().st_size+56693376==arms["matrix32"]["new_projected_bytes"]
    result=dict(status="DENSE19_PAYLOAD_PYTHON_PASS",old_code_bytes=c.stat().st_size,old_code_sha256=digest(c),new_code_bytes=new.stat().st_size,
      new_code_sha256=digest(new),scale16_sha256=digest(s),scale16_bytes=s.stat().st_size,
      groups=code_groups,exact_codes=code_groups*G,matrices=rows,
      actual_mixed32=dict(code_bytes=mixc.stat().st_size,code_sha256=digest(mixc),scale_bytes=mixs.stat().st_size,scale_sha256=digest(mixs),matrices=mixrows),
      projected_mixed_arms=arms,unchanged_bf16_bytes=56693376,
      pure_pentary_projected_bytes=new.stat().st_size+s.stat().st_size+56693376,
      selection_sha256=SEL,ideal_bits_per_weight=math.log2(5),physical_payload_bits_per_weight=NEW*8/64)
    write(out/"packing-receipt.json",result)
    print("DENSE19_PYTHON_PASS",code_groups,code_groups*G,new.stat().st_size,result["pure_pentary_projected_bytes"],json.dumps(arms))
if __name__=="__main__":
    assert len(sys.argv)==2;run(Path(sys.argv[1]).resolve())

