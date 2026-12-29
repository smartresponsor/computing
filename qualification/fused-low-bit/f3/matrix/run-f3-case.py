#!/usr/bin/python3
"""Bootstrap caller, exactly one E29 pilot pair per invocation. No automatic retry."""
import hashlib,json,math,os,pathlib,re,runpy,socket,stat,subprocess,sys,time,uuid
ROOT=pathlib.Path(__file__).resolve().parent
R=runpy.run_path(str(ROOT/"stage2-worker-role.py"));P=R["P"];W=R["W"];A=W["A"];need=W["need"]
CASES_SHA='461f70ad7a2138af68e76cac18d77dd7de72e6cb4240188f11a20062f20ee3ab'
PROFILE={'worker-contract.py': 'fb8bfacd540e4216ed87b9c03dfb6fde650e693d782795555115bfe58fc37cc8', 'roles.py': '5d39a0e6b9ca8ce833a25e8f02197e9270605992b6a93035a677e22e17a279f2', 'e29-timing-contract.py': '80d9b3f1bd445f75e51f00e6774677a6a6dc61631494ef01e398196ed3537643', 'e29-private-worker-relay.py': '9b7dac6d37e5481c074d0c8509030cf592fb8555459b7ec5447cda2c123cbb47', 'e28-matrix-v1.json': '4a2becc114c8ba9a4489cddf8cb5378e3c2875e61d7d147ae9c97c6bdf3edce9', 'stage0-preflight.py': 'd405ddd35c7342c804ff81d6a8c12b15aa17f1a5924f4ff9ee6e467a29b61e3c', 'stage2-sensor-role.py': '9de1f9ddb3bcb56c1cbfbc8812a13fd9202bc6e66214357a2ffb482d9f4b06ce', 'stage2-worker-role.py': '275052fce1878211dfe1cb8886c6dd9e12b3d04161ace51889958314fb2a4dbd', 'admission.py': '30b3f8232168f32d928494d5fe4049e3ad9de3d2c2e29575a7eaf2392281c324', 'stage2-coordinator.py': '39e95fa537da4b8311e6d0f20f3480725b1d267c7074da32be4cdb561e9f85fc', 'e29-pair-wire.py': '81b1d027d9c92f42c38ffe105ee7d864893e48320dbbae163686739cf564c1df', 'sensor-contract.py': '15423926fe3af57eb2acd6dd8f11c5be44dfa706d07b714f9f5fb03adf151012'}
def sha(v):return hashlib.sha256(v).hexdigest()
def cool_ok(sample):
    t,u,total,used,free,power=sample
    return all(math.isfinite(x) for x in sample) and 0<=t<=67 and u==0 and total>=4000 and 0<=used and free>=1024 and power>=0
def cooldown(m):
    end=time.monotonic()+75;streak=0
    while True:
        need(int(time.time())+35<m["not_after"],"RECOVERY_WINDOW")
        q=subprocess.run(["/usr/bin/nvidia-smi","-i","0000:01:00.0","--query-gpu=temperature.gpu,utilization.gpu,memory.total,memory.used,memory.free,power.draw","--format=csv,noheader,nounits"],capture_output=True,text=True,timeout=5,check=True,env={"PATH":"/usr/bin:/bin","LC_ALL":"C"})
        need(not q.stderr and len(q.stdout.splitlines())==1,"COOLDOWN_QUERY")
        sample=tuple(float(x.strip()) for x in q.stdout.strip().split(","))
        need(len(sample)==6,"COOLDOWN_SCHEMA")
        streak=streak+1 if cool_ok(sample) else 0
        print(json.dumps({"pre_case_cooldown":sample,"streak":streak}),flush=True)
        if streak==2:return
        need(time.monotonic()+3<end,"COOLDOWN_TIMEOUT");time.sleep(3)
def checked_read(path,uid,cap):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        need(stat.S_ISREG(st.st_mode) and st.st_uid==uid and not st.st_mode&0o022 and st.st_nlink==1 and 0<st.st_size<=cap,"FILE_CUSTODY")
        raw=f.read(cap+1);after=os.fstat(f.fileno())
        need(len(raw)==st.st_size and (st.st_dev,st.st_ino,st.st_size,st.st_ctime_ns)==(after.st_dev,after.st_ino,after.st_size,after.st_ctime_ns),"FILE_DRIFT")
        return raw
def validate_result(result,row,case,job,nonce):
    need(result["status"]=="GPU_F3_PAIR_PASS_NOT_FULL_QUALIFICATION" and result["fixture"]==row["fixture"] and result["repeat"]==row["repeat"] and result["nonce"]==nonce and result["live_authorized"] is True,"RESULT")
    need(result["output_sha256"]==[case["y_sha256"]]*2 and len(result["output_i64le"])==2,"OUTPUT_COUNT")
    outputs=[]
    for value in result["output_i64le"]:
        need(isinstance(value,str) and len(value)==16*case["output_elements"] and re.fullmatch("[0-9a-f]+",value),"OUT_HEX")
        raw=bytes.fromhex(value);need(sha(raw)==case["y_sha256"],"INDEPENDENT_OUTPUT");outputs.append(raw)
    pair=result["pair"];wire=W["PAIR"];contract=wire["contract"]
    expected=dict(zip(contract.IDENTITY,job.decode().strip().split()[1:10],strict=True))
    receipt=contract.validate_pair(pair,expected,case,outputs)
    need(sha(A["encode"](pair))==result["pair_timing_sha256"],"TIMING_HASH")
    head=("PAIR1 "+" ".join(pair[k] for k in contract.IDENTITY)+" "+" ".join(str(pair[k]) for k in wire["PAIR_NUMBERS"])+"\n").encode()
    frames=[head]
    for step,raw in zip(pair["steps"],outputs,strict=True):
        frames.append((" ".join(["STEP1",step["mode"],str(step["iteration"]),str(step["api_wall_ns"]),step["output_sha256"],*(str(step[k]) for k in wire["STEP_NUMBERS"])])+"\n").encode())
        frames.append(f"DATA1 {step['mode']} {len(raw)//8} {raw.hex()}\n".encode())
    need(sha(b"".join(frames))==result["pair_wire_sha256"],"WIRE_HASH")
    need(all(result[k] in ("removed","empty") for k in ("worker_cleanup","sensor_cleanup")) and receipt["status"]=="PAIR_CONTRACT_VALIDATED_NOT_LIVE_QUALIFICATION","ROLE_OR_TIMING")
    return receipt
def main():
    need(os.getuid()==1000 and len(sys.argv)==2 and sys.argv[1] in tuple(str(i) for i in range(44)),"CALLER_CASE")
    index=int(sys.argv[1])
    raw=(ROOT/"cases.json").read_bytes();need(sha(raw)==CASES_SHA,"CASE_PIN");rows=json.loads(raw)
    active=pathlib.Path("/opt/aeqh-native/e28-gpu-capsule")
    for name,pin in PROFILE.items():need(sha(checked_read(active/name,0,1_000_000))==pin,"PROFILE_PIN:"+name)
    grant_raw=checked_read(active/"grant.json",0,16384)
    reg=W["registry"]();m=A["parse"](grant_raw,reg,P["boot"](),int(time.time()),W["WORKER_SHA"],R["SUPERVISOR_SHA"])
    need(m["version"]==2 and m["scope"]=="f3-layout-matrix" and m["cases"]==rows,"PILOT_SCOPE")
    receipts=ROOT/("receipts-"+m["campaign"]);receipts.mkdir(mode=0o700,exist_ok=True);A["state_dir"](receipts)
    for j in range(index):
        prior=json.loads(checked_read(receipts/f"{j}.json",1000,R["BIG_CAP"]))
        q=dict(op="worker-bind",campaign=m["campaign"],fixture=rows[j]["fixture"],repeat=rows[j]["repeat"],nonce=prior["nonce"])
        job,e,_=W["bind"](q,m,reg)
        validate_result(prior,rows[j],e,job,prior["nonce"]);need(prior["coordinator_cleanup"] in ("removed","empty"),"PRIOR_CLIENT_RECEIPT")
    need(not (receipts/f"{index}.json").exists() and not (receipts/f"{index}.attempt").exists(),"NO_RETRY")
    for role in ("sensor","worker"):
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
            s.settimeout(2)
            try:s.connect(str(P["path"](role)))
            except PermissionError:pass
            else:raise ValueError("PRIVATE_SOCKET_EXPOSED")
    cooldown(m)
    need(checked_read(active/"grant.json",0,16384)==grant_raw,"GRANT_DRIFT")
    row=rows[index];n=uuid.uuid4().hex;d=time.monotonic()+35
    q=dict(op="worker-bind",campaign=m["campaign"],fixture=row["fixture"],repeat=row["repeat"],nonce=n)
    job,e,_=W["bind"](q,m,reg)
    A["exclusive"](receipts/f"{index}.attempt",A["encode"](q))
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
        s.settimeout(3);s.connect(str(P["path"]("coordinator")))
        R["send"](s,dict(q,op="run-case"),d)
        ready=R["recv"](s,d);need(ready["status"]=="COORDINATOR_READY" and ready["nonce"]==n,"READY")
        w=ready["witness"];cg=P["verify"](w,"coordinator");R["send"](s,{"op":"ack","nonce":n},d)
        result=R["recv"](s,d,R["BIG_CAP"])
        timing=validate_result(result,row,e,job,n)
        s.settimeout(R["left"](d));need(s.recv(1)==b"","TRAILING")
    result["coordinator_cleanup"]=P["clean"](w,cg)
    A["exclusive"](receipts/f"{index}.json",A["encode"](result))
    print(json.dumps(dict(status="F3_GPU_PAIR_PASS",fixture=row["fixture"],case=index,samples=result["samples"],cold_ms=timing["cold_api_ns"]/1e6,warm_ms=timing["warm_api_ns"]/1e6,pair_ms=timing["pair_wall_ns"]/1e6,host_prepare_ms=result["pair"]["host_prepare_ns"]/1e6,context_init_ms=result["pair"]["context_init_ns"]/1e6,cleanup=result["coordinator_cleanup"],receipt=str(receipts/f"{index}.json"),sha256=sha((receipts/f"{index}.json").read_bytes()))),flush=True)
if __name__=="__main__":main()
