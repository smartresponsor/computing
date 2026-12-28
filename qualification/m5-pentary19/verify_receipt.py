"""Validate the dense19 metadata and codec-only measurements without model execution."""
import hashlib,json,math,re,statistics,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
SEL="2909016eaffd4efbc823a3df94de085835df07916211f043f745047c44ad630b"
def read(p):return json.loads(p.read_bytes())
def digest(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1048576),b""):h.update(b)
    return h.hexdigest()
def verify(r,log):
    assert r["status"]=="DENSE19_PAYLOAD_PYTHON_PASS" and r["selection_sha256"]==SEL
    assert r["groups"]==1658880 and r["exact_codes"]==106168320
    assert r["old_code_bytes"]==r["groups"]*22 and r["new_code_bytes"]==r["groups"]*19
    assert r["scale16_bytes"]==r["groups"]*2 and r["unchanged_bf16_bytes"]==56693376
    assert r["pure_pentary_projected_bytes"]==r["new_code_bytes"]+r["scale16_bytes"]+r["unchanged_bf16_bytes"]
    assert math.ceil((5**64-1).bit_length()/8)==19 and len(r["matrices"])==210
    assert sum(x["groups"] for x in r["matrices"])==1658880
    assert sum(x["new_code_bytes"] for x in r["matrices"])==r["new_code_bytes"]
    offset=0;names=set()
    for m in r["matrices"]:
        assert m["new_code_offset"]==offset and m["name"] not in names and m["new_code_bytes"]==m["groups"]*19
        offset+=m["new_code_bytes"];names.add(m["name"])
    for a,v in r["projected_mixed_arms"].items():
        assert v["extra_bytes_saved"]==3*v["pentary_groups"]
        assert v["old_projected_bytes"]-v["new_projected_bytes"]==v["extra_bytes_saved"]
        assert 113095296-v["new_projected_bytes"]==v["total_saved_vs_int4"]
    m=r["actual_mixed32"];assert m["code_bytes"]+m["scale_bytes"]+56693376==r["projected_mixed_arms"]["matrix32"]["new_projected_bytes"]
    assert len(m["matrices"])==210 and sum(x["kind"]=="pentary19" for x in m["matrices"])==18
    assert sum(x["groups"] for x in m["matrices"] if x["kind"]=="pentary19")==55296
    co=so=0;seen=set()
    for x in m["matrices"]:
        assert x["name"] not in seen and x["code_offset"]==co and x["scale_offset"]==so
        assert x["code_bytes"]==x["groups"]*(19 if x["kind"]=="pentary19" else 32)
        assert x["scale_bytes"]==x["groups"]*2
        co+=x["code_bytes"];so+=x["scale_bytes"];seen.add(x["name"])
    assert co==m["code_bytes"] and so==m["scale_bytes"] and seen==names
    assert "C_PARITY_PASS groups=1658880 digits=106168320 fixtures=4421" in log
    pairs=[list(map(int,x)) for x in re.findall(r"^CODEC_PAIR (\d+) (\d+) (\d+)$",log,re.M)]
    assert [k for k,_,_ in pairs]==list(range(7)) and all(a>0 and b>0 for _,a,b in pairs)
    old=[a for _,a,b in pairs];new=[b for _,a,b in pairs]
    med=lambda x:statistics.median(x)
    return dict(old_code_bytes=r["old_code_bytes"],new_code_bytes=r["new_code_bytes"],code_reduction_fraction=1-r["new_code_bytes"]/r["old_code_bytes"],
      pure_pentary_projected_bytes=r["pure_pentary_projected_bytes"],pure_bytes_saved_vs_old=4976640,
      pure_bytes_saved_vs_int4=113095296-r["pure_pentary_projected_bytes"],
      mixed32_new_projected_bytes=m["code_bytes"]+m["scale_bytes"]+56693376,
      mixed32_saved_vs_int4=r["projected_mixed_arms"]["matrix32"]["total_saved_vs_int4"],
      old_median_ns=med(old),new_median_ns=med(new),old_range_ns=[min(old),max(old)],new_range_ns=[min(new),max(new)],
      ratio_of_medians=med(new)/med(old),median_paired_ratio=med([b/a for _,a,b in pairs]),codec_pairs=pairs)
if __name__=="__main__":
    args=sys.argv[1:];assert len(args) in (1,2)
    if len(args)==2:
        root,out=map(Path,args);d=root/"packing19-v1";src=root/"scale-fp16-v1"
        r=read(d/"packing-receipt.json");log=(d/"verify.log").read_text()
        for p,k in [(src/"pentary.codes.bin","old_code_sha256"),(d/"pentary.codes19.bin","new_code_sha256"),(src/"pentary.scales-fp16.bin","scale16_sha256")]:assert digest(p)==r[k]
        for p,k in [(d/"matrix32.codes-mixed19.bin","code_sha256"),(d/"matrix32.scales-fp16.bin","scale_sha256")]:assert digest(p)==r["actual_mixed32"][k]
        with (d/"pentary.codes19.bin").open("rb") as f:
            for m in r["matrices"]:assert f.tell()==m["new_code_offset"] and hashlib.sha256(f.read(m["new_code_bytes"])).hexdigest()==m["new_code_sha256"]
            assert not f.read(1)
        with (d/"matrix32.codes-mixed19.bin").open("rb") as c,(d/"matrix32.scales-fp16.bin").open("rb") as s:
            for m in r["actual_mixed32"]["matrices"]:
                assert c.tell()==m["code_offset"] and s.tell()==m["scale_offset"]
                assert hashlib.sha256(c.read(m["code_bytes"])).hexdigest()==m["code_sha256"]
                assert hashlib.sha256(s.read(m["scale_bytes"])).hexdigest()==m["scale_sha256"]
            assert not c.read(1) and not s.read(1)
        assert digest(d/"verify")=="966647cba1e4b7f6bc75d7b786170c91d4d59b542d61aef95d044f921a52d701"
        assert digest(HERE.parent/"m5-scale-fp16/receipt.json")=="666d5176c23dcf7d354b3a2e2c9a19eafc62d671d90aee593abc6ba08c2c416f"
        assert digest(HERE.parent/"m5-matrix-allocation/receipt.json")=="a957f71d11eb631a448dd6c20d29f1750046604470ee96a2d22231367abe1b88"
        combined=dict(status="M5_PENTARY19_EXACT_PAYLOAD_AND_CODEC_PASS",protocol_commit="93ca4cc8578185a74204e3e4826962457e4720c9",
          packing=r,c_log=log,c_binary_sha256=digest(d/"verify"),summary=verify(r,log),
          local_artifacts_sha256={p.name:digest(p) for p in d.iterdir() if p.is_file()})
        out.write_text(json.dumps(combined,indent=2,sort_keys=True)+"\n")
    else:
        combined=read(Path(args[0]));assert combined["status"]=="M5_PENTARY19_EXACT_PAYLOAD_AND_CODEC_PASS"
        assert verify(combined["packing"],combined["c_log"])==combined["summary"]
    print("DENSE19_RECEIPT_VERIFIED",json.dumps(combined["summary"],sort_keys=True))

