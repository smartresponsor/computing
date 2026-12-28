#!/usr/bin/env python3
"""Derive a separately held E29 data plane from exact successful Stage3 scripts.
No install, grants, GPU commands or active profile changes.
"""
import hashlib
from pathlib import Path
import sys
import shutil

base,out,worker,supervisor,stable=map(Path,sys.argv[1:])
assert out.is_dir() and not list(out.iterdir()) and out.name.startswith("e29-native-draft.")
here=Path(__file__).resolve().parent
pins={
"admission.py":"91f3bbe470229fbf08fc60706dcbed8d7de84eb7f6e4133eb14efa5a066b83ac",
"worker-contract.py":"2aa138c444f4e3849a6a71760798486941a9bb311582a7b0bbf5234298bf7871",
"stage2-worker-role.py":"cc576c6f0d0aebd37ef32a52bdc5d999acd82f6331ff3228f4663acc2d3d14f1",
"stage2-coordinator.py":"886d38ae19cdde2bc6370395cd5bd8096a828c3663ade48075674e6b2531ec38",
"stage2-private-worker-relay.py":"86f31299d4d247d1e1cc54ae74582d3ae30da79cd59e3491959a16a73d92596f",
"roles.py":"5d39a0e6b9ca8ce833a25e8f02197e9270605992b6a93035a677e22e17a279f2",
}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def rep(s,a,b):
    if s.count(a)!=1:raise ValueError("SOURCE_DRIFT "+a[:100])
    return s.replace(a,b)
for name,digest in pins.items():
    assert sha(base/name)==digest,name
    shutil.copyfile(base/name,out/name)
for name in ("e29-timing-contract.py","e29-pair-wire.py"):
    shutil.copyfile(here/name,out/name)
manifest=here.parent/"fixtures/e28-stage3-v1.json"
assert sha(manifest)=="e0de07f36eb16543e3f4f43b9ca34ff8610c764e99778f376c0e5b269573433a"
shutil.copyfile(manifest,out/"e28-matrix-v1.json")
wsha,ssha=sha(worker),sha(supervisor)
# Preserve exact E28 ledger implementation and introduce a disjoint scope/version.
p=out/"admission.py";s=p.read_text()
s=rep(s,'m["version"]==1 and m["scope"] in ("e28-stage2-pilot","e28-stage2-batch")','m["version"]==2 and m["scope"] in ("e29-pair-pilot","e29-pair-batch")')
s=rep(s,'m["scope"]=="e28-stage2-pilot"','m["scope"]=="e29-pair-pilot"')
s=rep(s,'"idle_return":True},"PROOF")','"idle_return":True,"timing_pair":True},"PROOF")')
p.write_text(s)
p=out/"worker-contract.py";s=p.read_text()
s=rep(s,'WORKER_SHA="f7d5059de9de746c42aee399362cc53b6881c8a5c72a99f4b844e256ee6a149e"',f'WORKER_SHA="{wsha}"')
s=rep(s,"WORKER_BYTES=2059440",f"WORKER_BYTES={worker.stat().st_size}")
s=rep(s,"MAX_WIRE=16*27648+1024",'MAX_WIRE=2*(16*27648+128)+4096\nPAIR=runpy.run_path(str(ROOT/"e29-pair-wire.py"))')
i=s.index('    full=e["output_elements"]>16');j=s.index("def sealed_elf(",i)
s=s[:i]+'''    full=e["output_elements"]>16
    need(full and m["version"]==2 and m["scope"] in ("e29-pair-pilot","e29-pair-batch"),"E29_SCOPE")
    binding={"case_id":e["id"],"campaign_nonce":q["nonce"],"worker_sha256":m["worker_sha256"],"manifest_sha256":MATRIX_SHA,
             "supervisor_sha256":m["supervisor_sha256"],"packed_sha256":e["packed_sha256"],"x_sha256":e["x_sha256"],"y_sha256":e["y_sha256"],"pci":"00000000:01:00.0"}
    job=("JOB29 "+" ".join(binding[k] for k in PAIR["contract"].IDENTITY)+" 2\\n").encode("ascii")
    need(len(job)<=512,"JOB29_CAP");return job,e,True
def outer_job(e):
    return f"JOB e29-gold-pair-held-v1 {e['id']} 00000000:01:00.0 {e['y_sha256']} 2\\n".encode("ascii")
def exact_wire(wire,job,e,full):
    need(full and 0<len(wire)<=min(MAX_WIRE,32*e["output_elements"]+4096),"E29_WIRE_CAP")
    fields=job.decode("ascii").strip().split(" ")
    need(len(fields)==11 and fields[0]=="JOB29" and fields[-1]=="2","JOB29_SCHEMA")
    expected=dict(zip(PAIR["contract"].IDENTITY,fields[1:10],strict=True))
    pair,outputs,result=PAIR["decode"](wire.splitlines(keepends=True),expected,e)
    need(result["status"]=="PAIR_CONTRACT_VALIDATED_NOT_LIVE_QUALIFICATION","E29_PAIR_CONTRACT")
    return pair,outputs
def supervisor_wire(e,outputs):
    # Both actual vectors are independently decoded and carried to Rust.
    need(len(outputs)==2 and all(len(raw)==8*e["output_elements"] and hashlib.sha256(raw).hexdigest()==e["y_sha256"] for raw in outputs),"E29_OUTPUT")
    return b"RESULT "+outer_job(e)[4:-1]+b" PASS 0 0\\n"+b"".join(f"DATA i64le {e['output_elements']} {raw.hex()}\\n".encode("ascii") for raw in outputs)+b"GUARDS 2\\n"
def protected_read(path,cap):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        need(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1 and 0<st.st_size<=cap,"E29_FILE_CUSTODY")
        data=f.read(cap+1)
        need(len(data)==st.st_size,"E29_FILE_SIZE")
        return data
'''+s[j:]
# runpy's namespace contract object is loaded as module attribute by the decoder.
p.write_text(s)
p=out/"stage2-worker-role.py";s=p.read_text()
s=rep(s,"LIVE_ROLE_PROFILE_ENABLED=True","LIVE_ROLE_PROFILE_ENABLED=False")
s=rep(s,'SUPERVISOR_SHA="cfe3f37c14fe99562a61e53d701b3f12a0725a475b1097ce4b91bab40ea06e89"',f'SUPERVISOR_SHA="{ssha}"')
s=rep(s,'["e28-worker","--e28-stage3-full-candidate"]','["e29-worker","--e29-native-pair-candidate"]')
s=rep(s,'wire=read_eof(a,d);raw=W["exact_wire"](wire,job,e,full)','wire=read_eof(a,d);pair,outputs=W["exact_wire"](wire,job,e,full)')
s=rep(s,'"output_sha256":hashlib.sha256(raw).hexdigest()','"output_sha256":[hashlib.sha256(raw).hexdigest() for raw in outputs]')
s=rep(s,'("WORKER_RESULT_PENDING_OUTER_CLEANUP","GPU_STAGE2_CASE_PASS_NOT_FULL_QUALIFICATION")','("WORKER_RESULT_PENDING_OUTER_CLEANUP","GPU_E29_PAIR_PASS_NOT_FULL_QUALIFICATION")')
p.write_text(s)
p=out/"stage2-private-worker-relay.py";s=p.read_text()
s=rep(s,'need(full==expected_full and outer(d,512)==job,"RUST_BINDING")','need(full==expected_full and outer(d,512)==W["outer_job"](e),"RUST_BINDING")')
s=rep(s,'wire=result["wire"].encode("ascii");raw=W["exact_wire"](wire,job,e,full)','wire=result["wire"].encode("ascii");pair,outputs=W["exact_wire"](wire,job,e,full)')
s=rep(s,'need(hashlib.sha256(raw).hexdigest()==result["output_sha256"],"OUTPUT_HASH")','need([hashlib.sha256(raw).hexdigest() for raw in outputs]==result["output_sha256"],"OUTPUT_HASH")')
i=s.index('    A["exclusive"](receipt.parent/"actual-output.i64le",raw)')
s=s[:i]+'''    for mode,raw in zip(("cold","warm"),outputs,strict=True):
        A["exclusive"](receipt.parent/f"actual-{mode}.i64le",raw)
    A["exclusive"](receipt.parent/"pair-wire.raw",wire)
    timing=A["encode"](pair)
    A["exclusive"](receipt.parent/"pair-timing.json",timing)
    A["exclusive"](receipt,A["encode"]({"status":"GPU_E29_PAIR_VERIFIED","job":job.decode().rstrip(),"nonce":q["nonce"],"worker":w,"child":c,"cleanup":state,"output_sha256":[hashlib.sha256(raw).hexdigest() for raw in outputs],"wire_sha256":hashlib.sha256(wire).hexdigest(),"timing_sha256":hashlib.sha256(timing).hexdigest(),"exit":0,"guards":2}))
    emit(W["supervisor_wire"](e,outputs)+f"CONTAINED {w['invocation']} {c['pid']} {c['start_ticks']} {state} ZERO\\n".encode())
if __name__=="__main__":
    need(R["LIVE_ROLE_PROFILE_ENABLED"] and sys.argv[1:]==["--pair-relay"],"E29_RELAY_HELD_OR_MODE")
    main(True)
'''
(out/"e29-private-worker-relay.py").write_text(s);p.unlink()
p=out/"stage2-coordinator.py";s=p.read_text()
s=rep(s,"LIVE_COORDINATOR_PROFILE_ENABLED=True","LIVE_COORDINATOR_PROFILE_ENABLED=False")
import re
s,n=re.subn(r"SUPERVISOR_BYTES=\d+",f"SUPERVISOR_BYTES={supervisor.stat().st_size}",s);assert n==1
s=rep(s,'native_collector::tests::owner_native_stage2_capsule','native_collector::tests::owner_native_e29_capsule')
s=rep(s,'session=job.decode().split(" ")[1]','session="e29-gold-pair-held-v1"')
s=rep(s,'b"E28_GPU_STAGE2_CASE_SUPERVISOR_PASS\\n"','b"E29_GPU_PAIR_SUPERVISOR_PASS\\n"')
i=s.index('        numeric=A["read_state"](out/"numeric-receipt.json")');j=s.index('        R["send"](sensor,{"op":"stop"',i)
s=s[:i]+'''        numeric=A["read_state"](out/"numeric-receipt.json")
        wire=W["protected_read"](out/"pair-wire.raw",W["MAX_WIRE"])
        pair,outputs=W["exact_wire"](wire,job,e,full)
        timing=W["protected_read"](out/"pair-timing.json",4096)
        need(A["encode"](pair)==timing,"E29_TIMING_RECEIPT")
        for mode,actual in zip(("cold","warm"),outputs,strict=True):
            need(W["protected_read"](out/f"actual-{mode}.i64le",8*e["output_elements"])==actual,"E29_RAW_CUSTODY")
        need(numeric["status"]=="GPU_E29_PAIR_VERIFIED" and numeric["nonce"]==n and numeric["job"]==job.decode().rstrip() and numeric["exit"]==0 and numeric["guards"]==2 and numeric["cleanup"] in ("empty","removed") and numeric["output_sha256"]==[e["y_sha256"],e["y_sha256"]] and numeric["wire_sha256"]==hashlib.sha256(wire).hexdigest() and numeric["timing_sha256"]==hashlib.sha256(timing).hexdigest(),"E29_NUMERICAL_WITNESS")
'''+s[j:]
s=rep(s,'"idle_return":True}','"idle_return":True,"timing_pair":True}')
s=rep(s,'"GPU_STAGE2_CASE_PASS_NOT_FULL_QUALIFICATION"','"GPU_E29_PAIR_PASS_NOT_FULL_QUALIFICATION"')
s=rep(s,'"output_sha256":e["y_sha256"],"output_i64le":actual.hex()','"output_sha256":[e["y_sha256"],e["y_sha256"]],"output_i64le":[actual.hex() for actual in outputs],"pair":pair,"pair_wire_sha256":numeric["wire_sha256"],"pair_timing_sha256":numeric["timing_sha256"]')
p.write_text(s)
# Exact E28 sensor and preflight contracts; the sensor entry is held in the draft.
for name,digest in {
    "sensor-contract.py":"15423926fe3af57eb2acd6dd8f11c5be44dfa706d07b714f9f5fb03adf151012",
    "stage0-preflight.py":"d405ddd35c7342c804ff81d6a8c12b15aa17f1a5924f4ff9ee6e467a29b61e3c",
    "stage2-sensor-role.py":"9de1f9ddb3bcb56c1cbfbc8812a13fd9202bc6e66214357a2ffb482d9f4b06ce",
}.items():
    assert sha(stable/name)==digest,name
    raw=(stable/name).read_bytes()
    if name=="stage2-sensor-role.py":
        text=rep(raw.decode(),"LIVE_SENSOR_ROLE_ENABLED=True","LIVE_SENSOR_ROLE_ENABLED=False")
        (out/name).write_text(text)
    else:(out/name).write_bytes(raw)
print("E29_NATIVE_DRAFT_HELD",wsha,ssha)
