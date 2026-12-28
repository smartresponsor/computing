#!/usr/bin/python3
"""Read-only protected E29 audit. No GPU, services, grants or executable imports."""
import datetime as dt, gzip, hashlib, json, math, os, pathlib, re, stat, subprocess, sys, tempfile
BASE=pathlib.Path("/home/alex/smartresponse/.worktrees/computing-e28-supervisor-20261226/qualification/e28-external-supervisor/fixtures")
STATE=pathlib.Path("/var/lib/aeqh-e28-coordinator")
INDEX="fcc305c56618b02781604fb0405fbc1617feab3988119c3dbf03b24e32fd8fba"
ARCHIVE="f3ee8098cd903eeec3f28e0a22d34bcf3982b853b4e2960746a4020cd5f201f0"
MANIFEST="e0de07f36eb16543e3f4f43b9ca34ff8610c764e99778f376c0e5b269573433a"
BOOT="f6043cc4c37a412095105726b556900d"
CAMPAIGNS={"80879f3de6564b5695e5531686f0aee6":2,"432a2c7bc28541edbfec1f16cd72b729":46}
IDENTITY=("case_id","campaign_nonce","worker_sha256","manifest_sha256","supervisor_sha256","packed_sha256","x_sha256","y_sha256","pci")
PAIRNUM=("host_prepare_ns","context_init_ns","release_weights_ns","close_ns","pair_wall_ns","final_live_bytes","release_count")
STEPNUM=("launches","guard_checks","weight_uploads","allocs","frees","h2d_bytes","d2h_bytes","retained_bytes","alloc_ns","h2d_ns","launch_sync_ns","d2h_ns","free_ns")
FAULT=re.compile(r"\b(xid|nvrm|aer|pcie|acpi)\b|fallen off",re.I)
def need(ok,why):
    if not ok: raise RuntimeError(why)
def sha(raw): return hashlib.sha256(raw).hexdigest()
def read(path,cap,uid=None,pin=None):
    need(path.resolve()==path,"PATH")
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        need(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and 0<=st.st_size<=cap,"CUSTODY")
        if uid is not None: need(st.st_uid==uid and stat.S_IMODE(st.st_mode)==0o600,"PROTECTED_CUSTODY")
        b=f.read(cap+1);end=os.fstat(f.fileno())
        need(len(b)==st.st_size and (st.st_dev,st.st_ino,st.st_size,st.st_ctime_ns)==(end.st_dev,end.st_ino,end.st_size,end.st_ctime_ns),"DRIFT")
        need(pin is None or sha(b)==pin,"PIN")
        return b
def directory(path):
    st=path.lstat()
    need(path.resolve()==path and stat.S_ISDIR(st.st_mode) and st.st_uid==989 and stat.S_IMODE(st.st_mode)==0o700,"DIRECTORY_CUSTODY")
def load_inputs():
    index=json.loads(read(BASE/"e29-matrix-timing-receipt.json",2_000_000,pin=INDEX))
    compressed=read(BASE/"e29-matrix-client-receipts.jsonl.gz",4_000_000,pin=ARCHIVE)
    stream=gzip.decompress(compressed)
    need(len(stream)<16_000_000 and sha(stream)==index["canonical_receipt_stream_sha256"],"ARCHIVE_STREAM")
    rows=index["entries"]; lines=stream.splitlines(keepends=True)
    need(len(rows)==len(lines)==48 and index["pairs"]==48,"COUNT")
    manifest=json.loads(read(BASE/"e28-stage3-v1.json",100_000,pin=MANIFEST))
    registry={c["id"]:c for c in manifest["cases"]};need(len(registry)==16,"REGISTRY")
    seen=set();nonces=set();campaigns={k:set() for k in CAMPAIGNS};result=[]
    for e,line in zip(rows,lines,strict=True):
        c,i=e["campaign"],e["index"]; key=(e["fixture"],e["repeat"]);v=json.loads(line)
        need(c in CAMPAIGNS and type(i) is int and 0<=i<CAMPAIGNS[c] and i not in campaigns[c] and key not in seen and v["nonce"] not in nonces,"BINDING")
        need(sha(line)==e["client_sha256"] and key==(v["fixture"],v["repeat"]) and v["status"]=="GPU_E29_PAIR_PASS_NOT_FULL_QUALIFICATION" and v["live_authorized"] is True,"CLIENT")
        need(v["coordinator_cleanup"] in ("removed","empty"),"COORD_CLEANUP")
        campaigns[c].add(i); seen.add(key);nonces.add(v["nonce"]);result.append((e,v,registry[key[0]]))
    need(seen=={(k,r) for k in registry for r in (1,2,3)} and all(campaigns[c]==set(range(n)) for c,n in CAMPAIGNS.items()),"COVERAGE")
    return result
def expected_wire(pair,outputs):
    def frame(*parts):return (" ".join(map(str,parts))+"\n").encode("ascii")
    out=frame("PAIR1",*(pair[k] for k in IDENTITY),*(pair[k] for k in PAIRNUM))
    for step,b in zip(pair["steps"],outputs,strict=True):
        mode=step["mode"];out+=frame("STEP1",mode,step["iteration"],step["api_wall_ns"],step["output_sha256"],*(step[k] for k in STEPNUM))
        out+=frame("DATA1",mode,len(b)//8,b.hex())
    return out
def validate_pair(pair,outputs,case,n):
    need(pair["case_id"]==case["id"] and pair["campaign_nonce"]==n and pair["manifest_sha256"]==MANIFEST and pair["worker_sha256"]=="9f6b3a856815a5ae3f1b4230cdbd3112831ac32e9c58c9f6e0d038e7e7974b1d" and pair["supervisor_sha256"]=="03720353f865586474788f2fb65470db44b9221212e929bf8be3a779773b77d3" and pair["pci"]=="00000000:01:00.0","PAIR_ID")
    need(all(pair[k]==case[k] for k in ("packed_sha256","x_sha256","y_sha256")) and pair["final_live_bytes"]==0 and pair["release_count"]==1,"PAIR_FIXTURE")
    b,m,k=case["shape"];group=5 if case["alphabet"]=="ternary" else 3; w=m*((k+group-1)//group);x=b*k;y=8*b*m;guarded=y+64
    need(len(outputs)==2 and len(pair["steps"])==2 and w+x+guarded<=64*1024*1024,"SHAPE")
    for j,(step,raw) in enumerate(zip(pair["steps"],outputs,strict=True)):
        need(len(raw)==y and sha(raw)==case["y_sha256"]==step["output_sha256"],"OUTPUT")
        want=dict(mode=("cold","warm")[j],iteration=j+1,launches=j+1,guard_checks=j+1,weight_uploads=1,allocs=3-j,frees=2,h2d_bytes=x+guarded+(w if j==0 else 0),d2h_bytes=guarded,retained_bytes=w)
        need(all(step[key]==v for key,v in want.items()),"TRANSFER")
        need(all(type(step[key]) is int and 0<step[key]<=step["api_wall_ns"] for key in STEPNUM[-5:]) and sum(step[key] for key in STEPNUM[-5:])<=step["api_wall_ns"],"PHASE")
    need(0<sum(pair[k] for k in PAIRNUM[:4])+sum(s["api_wall_ns"] for s in pair["steps"])<=pair["pair_wall_ns"]<=5_000_000_000,"WALL")
def verify(e,v,case):
    d=STATE/e["campaign"];folder=d/f'case-{e["index"]}'
    directory(d);directory(folder)
    def p(name,cap):return read(folder/name,cap,989)
    i=e["index"];n=v["nonce"]
    begin=json.loads(read(d/f"{i}.begin",4096,989));terminal=json.loads(read(d/f"{i}.terminal",4096,989))
    need(begin=={"fixture":e["fixture"],"repeat":e["repeat"],"nonce":n} and terminal=={"nonce":n,"status":"VERIFIED_PASS"},"LEDGER")
    r=json.loads(p("receipt.json",1_000_000))
    need(r=={k:x for k,x in v.items() if k!="coordinator_cleanup"},"NATIVE_CLIENT_EQUALITY")
    outputs=[p("actual-"+mode+".i64le",221184) for mode in ("cold","warm")]
    need([x.hex() for x in outputs]==r["output_i64le"] and [sha(x) for x in outputs]==r["output_sha256"] and sum(map(len,outputs))==e["outputs_bytes"],"NATIVE_OUTPUT")
    nr=p("numeric-receipt.json",4096);numeric=json.loads(nr)
    timing=p("pair-timing.json",4096);pair=json.loads(timing)
    wire=p("pair-wire.raw",1_000_000)
    need(sha(nr)==e["native_numeric_sha256"]==r["numeric_receipt_sha256"] and sha(timing)==e["timing_sha256"]==r["pair_timing_sha256"]==numeric["timing_sha256"] and sha(wire)==e["wire_sha256"]==r["pair_wire_sha256"]==numeric["wire_sha256"],"PROTECTED_HASH")
    need(numeric["nonce"]==n and numeric["status"]=="GPU_E29_PAIR_VERIFIED" and numeric["exit"]==0 and numeric["guards"]==2 and numeric["output_sha256"]==r["output_sha256"] and all(t in ("removed","empty") for t in (numeric["cleanup"],r["worker_cleanup"],r["sensor_cleanup"])),"NUMERIC")
    need(pair==r["pair"] and wire==expected_wire(pair,outputs),"WIRE")
    validate_pair(pair,outputs,case,n)
    sensor=p("sensor.raw",65536);log=p("supervisor.log",262144)
    need(sha(sensor)==e["sensor_sha256"]==r["sensor_sha256"] and sha(log)==e["supervisor_log_sha256"]==r["supervisor_log_sha256"] and b"E29_GPU_PAIR_SUPERVISOR_PASS\n" in log,"HOST_HASH")
    frames=sensor.split(b"\n")[:-1]
    need(len(frames)==e["sensor_samples"]==r["samples"] and frames,"SAMPLES")
    peaks=[0.,0.,0.,0.];prev=None;first=None
    for frame in frames:
        f=[x.strip() for x in frame.decode("ascii").split(",")];need(len(f)==12 and f[1:3]==["00000000:01:00.0","7.5"],"SENSOR_ID")
        ts=dt.datetime.strptime(f[0],"%Y/%m/%d %H:%M:%S.%f").replace(tzinfo=dt.timezone.utc)
        vals=[float(x) for x in f[3:7]]
        need(all(math.isfinite(x) and x>=0 for x in vals) and vals[0]<75 and vals[3]<=100 and all(x=="Not Active" for x in f[7:]),"SENSOR_LIMIT")
        if prev is not None:
            gap=(ts-prev).total_seconds()*1000;need(0<gap<=200,"SENSOR_GAP");peaks[3]=max(peaks[3],gap)
        else: first=ts
        prev=ts
        peaks[:3]=[max(a,b) for a,b in zip(peaks[:3],vals[:3])]
    for label in ("before","after"):
        for kind in ("anchor","recent"):
            rec=[json.loads(l) for l in p(f"{label}-{kind}.jsonl",262144).splitlines()]
            need((kind!="anchor" or len(rec)==1) and all(z.get("_BOOT_ID")==BOOT and z.get("_TRANSPORT")=="kernel" and z.get("__CURSOR") and isinstance(z.get("MESSAGE"),str) for z in rec),"KERNEL_CUSTODY")
            if kind=="recent":need(not any(FAULT.search(z["MESSAGE"]) for z in rec),"KERNEL_FAULT")
    return (len(frames),sum(map(len,outputs)),peaks,first,prev,sha(p("receipt.json",1_000_000)))
def main():
    need(os.getuid()==os.geteuid()==0 and sys.argv[1:]==["--audit-only"],"OWNER_REQUIRED")
    directory(STATE);rows=load_inputs();issues=[];verified=[];samples=0;outbytes=0;peaks=[0.]*4;times=[]
    for e,v,case in rows:
        try:
            s,b,p,t0,t1,receipt_sha=verify(e,v,case);samples+=s;outbytes+=b;peaks=[max(a,z) for a,z in zip(peaks,p)];times.extend((t0,t1))
            verified.append({"campaign":e["campaign"],"index":e["index"],"fixture":e["fixture"],"repeat":e["repeat"],"nonce":v["nonce"],"native_receipt_sha256":receipt_sha})
        except Exception as exc:issues.append({"campaign":e["campaign"],"index":e["index"],"issue":str(exc)})
    for c,num in CAMPAIGNS.items():
        d=STATE/c;expected={f"{i}.{suffix}" for i in range(num) for suffix in ("begin","terminal")}
        actual={p.name for p in d.iterdir() if p.name.endswith((".begin",".terminal"))}
        if actual!=expected:issues.append({"campaign":c,"issue":"EXTRANEOUS_OR_MISSING_LEDGER"})
    idle={v["nonce"]:set() for v in verified};idle_note="not independently captured"
    if times:
        try:
            after=(min(times)-dt.timedelta(seconds=15)).strftime("%Y-%m-%d %H:%M:%S UTC")
            before=(max(times)+dt.timedelta(seconds=15)).strftime("%Y-%m-%d %H:%M:%S UTC")
            q=subprocess.run(["/usr/bin/journalctl","--boot="+BOOT,"--unit=aeqh-e28-gpu-sensor@*.service","--since="+after,"--until="+before,"--grep=E28_IDLE_OBSERVATION","--output=cat","--no-pager"],capture_output=True,timeout=25,check=False,env={"PATH":"/usr/bin:/bin","LC_ALL":"C"})
            need(q.returncode==0 and len(q.stdout)<=8_000_000,"IDLE_LOG_UNAVAILABLE")
            for line in q.stdout.splitlines():
                if b"E28_IDLE_OBSERVATION " not in line:continue
                obj=json.loads(line.split(b"E28_IDLE_OBSERVATION ",1)[1]);nonce=obj.get("nonce");phase=obj.get("phase")
                if nonce in idle and phase in ("baseline","final") and obj.get("streak")==2 and obj.get("utilization_pct")==0:idle[nonce].add(phase)
            idle_note="independent journal search complete; missing observations remain UNKNOWN"
        except Exception as exc:idle_note="independent journal export unavailable: "+str(exc)
    report={"status":"E29_PROTECTED_RAW_AUDIT_PASS" if not issues and len(verified)==48 and samples==2800 and outbytes==6266880 else "E29_PROTECTED_RAW_AUDIT_INCOMPLETE","matrix_sha256":INDEX,"archive_sha256":ARCHIVE,"pairs_verified":len(verified),"actual_launches":2*len(verified),"actual_output_bytes":outbytes,"sensor_samples":samples,"maxima":dict(zip(("temperature_c","power_w","vram_mib","gap_ms"),peaks)),"verified":verified,"issues":issues,"independent_idle_streaks_both":sum(s=={"baseline","final"} for s in idle.values()),"idle_note":idle_note,"limits":"Relative temperature/power/baseline not independently derivable absent captured baseline. Per-case coordinator verified gates and idle return; no production qualification.","production_ready":False}
    out=pathlib.Path(tempfile.mkdtemp(prefix="e29-raw-audit-export.",dir="/home/alex/smartresponse"));out.chmod(0o755)
    path=out/"audit.json";raw=(json.dumps(report,sort_keys=True,indent=2)+"\n").encode()
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o444)
    with os.fdopen(fd,"wb") as f:f.write(raw);f.flush();os.fsync(f.fileno())
    print(json.dumps({k:v for k,v in report.items() if k!="verified"}|{"path":str(path),"sha256":sha(raw)}))
if __name__=="__main__":main()
