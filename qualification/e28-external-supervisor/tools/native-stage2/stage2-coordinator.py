#!/usr/bin/python3
"""Sealed Stage2 campaign coordinator data plane. Profile activation held."""
import hashlib,json,os,pathlib,re,select,socket,stat,subprocess,sys,time,runpy,fcntl
ROOT=pathlib.Path(__file__).resolve().parent
R=runpy.run_path(str(ROOT/"stage2-worker-role.py"));P=R["P"];W=R["W"];A=R["A"];need=W["need"]
S=runpy.run_path(str(ROOT/"sensor-contract.py"))
LIVE_COORDINATOR_PROFILE_ENABLED=False
SUPERVISOR_SHA=R["SUPERVISOR_SHA"]
SUPERVISOR_BYTES=10287744
STATE=R["COORD_STATE"]
def check_ac():
    need(any((p/"type").is_file() and (p/"type").read_text().strip()=="Mains" and (p/"online").read_text().strip()=="1" for p in pathlib.Path("/sys/class/power_supply").iterdir()),"AC_LOST")
def preflight_journal(out,label):
    boot=P["boot"]().replace("-","")
    pattern=re.compile(r"\b(xid|nvrm|aer|pcie|acpi)\b|fallen off",re.I)
    for kind,extra in (("anchor",["-n","1"]),("recent",["--since=-10 min","--lines=all"])):
        result=subprocess.run(["/usr/bin/journalctl","--system","--dmesg","--no-pager","-o","json","--boot="+boot,*extra],capture_output=True,timeout=3,check=False,env={"PATH":"/usr/bin:/bin","LC_ALL":"C"})
        need(result.returncode==0 and not result.stderr and len(result.stdout)<=262144,"JOURNAL_PREFLIGHT_CAPTURE")
        rows=[json.loads(line) for line in result.stdout.splitlines()]
        need((kind!="anchor" or len(rows)==1) and all(v.get("_BOOT_ID")==boot and v.get("_TRANSPORT")=="kernel" and isinstance(v.get("MESSAGE"),str) and v.get("__CURSOR") for v in rows),"JOURNAL_PREFLIGHT_IDENTITY")
        A["exclusive"](out/f"{label}-{kind}.jsonl",result.stdout)
        if kind=="recent":need(not any(pattern.search(v["MESSAGE"]) for v in rows),"RECENT_KERNEL_FAULT_REVIEW")
    need(P["boot"]().replace("-","")==boot,"BOOT_CHANGED")
def public_request(q,m):
    need(set(q)=={"op","campaign","fixture","repeat","nonce"} and q["op"]=="run-case","PUBLIC_SCHEMA")
    need(q["campaign"]==m["campaign"] and A["hex_pin"](q["nonce"],32),"CAMPAIGN")
    W["bind"](dict(q,op="worker-bind"),m,W["registry"]())
    return q
def sensor_connect(q,d):
    p=P["path"]("sensor");st=p.lstat();need(stat.S_ISSOCK(st.st_mode) and st.st_uid==0 and st.st_gid==os.getgid() and stat.S_IMODE(st.st_mode)==0o660,"SENSOR_SOCKET")
    s=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
    try:
        s.settimeout(R["left"](d));s.connect(str(p));R["send"](s,dict(q,op="sensor-bind"),d)
        first=R["recv"](s,d);need(first["status"]=="SENSOR_READY" and first["nonce"]==q["nonce"],"SENSOR_READY")
        w=first["witness"];cg=P["verify"](w,"sensor")
        return s,w,cg,first
    except BaseException:s.close();raise
def exec_supervisor(fd):
    need(LIVE_COORDINATOR_PROFILE_ENABLED,"PROFILE_HOLD")
    R["role_context"]("coordinator")
    st=os.fstat(fd);need(st.st_size==SUPERVISOR_BYTES,"SUPERVISOR_SIZE")
    seals=fcntl.F_SEAL_WRITE|fcntl.F_SEAL_GROW|fcntl.F_SEAL_SHRINK|fcntl.F_SEAL_SEAL;need(fcntl.fcntl(fd,fcntl.F_GET_SEALS)==seals,"SUPERVISOR_SEALS")
    os.lseek(fd,0,os.SEEK_SET);h=hashlib.sha256()
    while b:=os.read(fd,65536):h.update(b)
    need(h.hexdigest()==SUPERVISOR_SHA,"SUPERVISOR_PIN");os.lseek(fd,0,os.SEEK_SET)
    names=("INVOCATION_ID","E28_STAGE2_RUN","E28_STAGE2_FIXTURE","E28_STAGE2_CAMPAIGN","E28_STAGE2_REPEAT","E28_STAGE2_NONCE","E28_PERSISTENT_SENSOR_SOCKET","E28_PERSISTENT_JOURNAL_DIR","E28_NUMERIC_RECEIPT")
    env={k:os.environ[k] for k in names};env.update(PATH="/usr/bin:/bin",LC_ALL="C",TZ="UTC",CUDA_VISIBLE_DEVICES="")
    os.execve(fd,["e28-supervisor","native_collector::tests::owner_native_stage2_capsule","--ignored","--exact","--nocapture"],env)
def ingest(message,n,baseline,paced,raw,d):
    need(message["status"]=="SENSOR_SAMPLE" and message["nonce"]==n,"SENSOR_SAMPLE")
    h=message["raw_hex"];need(isinstance(h,str) and len(h)<=4096 and re.fullmatch("[0-9a-f]+",h) and len(h)%2==0,"RAW_HEX")
    line=bytes.fromhex(h);need(line.endswith(b"\n") and line.count(b"\n")==1 and len(raw)+len(line)<65536,"SENSOR_CAPTURE")
    raw.extend(line);check_ac();paced.ingest(line[:-1],baseline,time.monotonic(),time.time())
def execute(q,m,out,offline_rehearsal=False):
    start=time.monotonic();d=start+25;n=q["nonce"]
    job,e,full=W["bind"](dict(q,op="worker-bind"),m,W["registry"]())
    session=job.decode().split(" ")[1]
    journal=out/"journal";journal.mkdir(mode=0o700)
    sensor=None;test=None;fd=None;w=None;cg=None;raw=bytearray()
    listener=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
    addr=out/"s.sock";need(len(os.fsencode(addr))<100,"SENSOR_LOCAL_SOCKET_CAP")
    listener.bind(str(addr));listener.listen(1)
    try:
        if not offline_rehearsal:preflight_journal(out,"before")
        sensor,w,cg,first=sensor_connect(q,d);baseline=first["baseline"];paced=S["RequestedSensor"]()
        fd=W["sealed_elf"](ROOT/"stage2-supervisor",SUPERVISOR_SHA,SUPERVISOR_BYTES)
        env={"PATH":"/usr/bin:/bin","LC_ALL":"C","TZ":"UTC","CUDA_VISIBLE_DEVICES":"","INVOCATION_ID":os.environ["INVOCATION_ID"],"E28_STAGE2_RUN":session,"E28_STAGE2_FIXTURE":q["fixture"],"E28_STAGE2_CAMPAIGN":q["campaign"],"E28_STAGE2_REPEAT":str(q["repeat"]),"E28_STAGE2_NONCE":n,"E28_PERSISTENT_SENSOR_SOCKET":str(addr),"E28_PERSISTENT_JOURNAL_DIR":str(journal),"E28_NUMERIC_RECEIPT":str(out/"numeric-receipt.json")}
        with (out/"supervisor.log").open("xb") as log:
            test=subprocess.Popen(["/usr/bin/python3","-I","-B",str(ROOT/"stage2-coordinator.py"),"--exec-supervisor",str(fd)],stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,pass_fds=(fd,),env=env)
            listener.settimeout(min(3,R["left"](d)));rust,_=listener.accept()
            with rust:
                pid,uid,gid=__import__("struct").unpack("3i",rust.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12));need(pid==test.pid and uid==P["uid"]("coordinator"),"RUST_PEER")
                R["send"](sensor,{"op":"start","nonce":n},d)
                begun=R["recv"](sensor,d);need(begun["status"]=="SENSOR_STARTED" and begun["nonce"]==n,"SENSOR_STARTED")
                child=begun["child"];need(P["proc"](child["pid"])==child and child["uid"]==w["member"]["uid"] and child["cgroup"]==w["member"]["cgroup"],"SENSOR_CHILD")
                requested=False
                while True:
                    readable,_,_=select.select([rust,sensor],[],[],min(.005,R["left"](d)))
                    if rust in readable:
                        x=rust.recv(2)
                        if not x:break
                        need(x==b"S" and not requested,"RUST_SENSOR_PROTOCOL");requested=True
                    if sensor in readable:ingest(R["recv"](sensor,d),n,baseline,paced,raw,d)
                    if requested:
                        fresh=paced.take(time.monotonic(),time.time())
                        if fresh is not None:rust.sendall(fresh);requested=False
            need(test.wait(timeout=min(3,R["left"](d)))==0,"RUST_POLICY_FAILED")
        logpath=out/"supervisor.log";marker=b"E28_SYNTHETIC_SUPERVISOR_PASS\n" if offline_rehearsal else b"E28_GPU_STAGE2_CASE_SUPERVISOR_PASS\n"
        need(logpath.stat().st_size<=262144 and marker in logpath.read_bytes(),"RUST_POLICY_WITNESS")
        numeric=A["read_state"](out/"numeric-receipt.json");actual=(out/"actual-output.i64le").read_bytes()
        need(numeric["status"]=="GPU_WORKER_VERIFIED" and numeric["nonce"]==n and numeric["exit"]==0 and numeric["guards"]==1 and numeric["cleanup"] in ("empty","removed") and hashlib.sha256(actual).hexdigest()==numeric["output_sha256"]==e["y_sha256"],"NUMERICAL_WITNESS")
        R["send"](sensor,{"op":"stop","nonce":n},d)
        while True:
            v=R["recv"](sensor,d)
            if v["status"]=="SENSOR_SAMPLE":
                ingest(v,n,baseline,paced,raw,d);continue
            need(v["status"]=="SENSOR_TERMINAL_PENDING_OUTER_CLEANUP" and v["nonce"]==n and v["witness"]==w and v["child"]==child and v["baseline"]==baseline,"SENSOR_TERMINAL")
            break
        tail=bytes.fromhex(v["partial_tail"]);need(b"\n" not in tail and len(raw)+len(tail)<65536,"RAW_TAIL")
        complete=S["validate_sensor_capture"](raw,paced.received,baseline)
        need(complete==v["complete_frames"] and hashlib.sha256(raw+tail).hexdigest()==v["raw_sha256"],"RAW_CUSTODY")
        A["exclusive"](out/"sensor.raw",raw+tail)
        sensor.settimeout(R["left"](d));need(sensor.recv(1)==b"","SENSOR_TRAILING")
        sensor.close();sensor=None
        cleanup=P["clean"](w,cg);w=None
        child_now=P["proc"](child["pid"]);need(child_now is None or child_now["start_ticks"]!=child["start_ticks"],"SENSOR_CHILD_REAP")
        need(v["final"]["utilization_pct"]==0 and v["final"]["vram_used_mib"]<=baseline["vram_used_mib"],"IDLE_RETURN")
        check_ac()
        if not offline_rehearsal:preflight_journal(out,"after")
        proof={"numeric_exact":True,"guards":True,"worker_zero":True,"worker_cleanup":True,"sensor_cleanup":True,"journal_continuity":True,"idle_return":True}
        summary={"status":"SYNTHETIC_DATA_PLANE_REHEARSAL_ONLY" if offline_rehearsal else "GPU_STAGE2_CASE_PASS_NOT_FULL_QUALIFICATION","nonce":n,"fixture":q["fixture"],"repeat":q["repeat"],"output_sha256":e["y_sha256"],"output_i64le":actual.hex(),"numeric_receipt_sha256":hashlib.sha256((out/"numeric-receipt.json").read_bytes()).hexdigest(),"supervisor_log_sha256":hashlib.sha256(logpath.read_bytes()).hexdigest(),"sensor_sha256":v["raw_sha256"],"samples":complete,"sensor_cleanup":cleanup,"worker_cleanup":numeric["cleanup"],"live_authorized":not offline_rehearsal}
        A["exclusive"](out/"receipt.json",A["encode"](summary));return (None if offline_rehearsal else proof),summary
    finally:
        listener.close()
        if sensor is not None:sensor.close()
        if test is not None and test.poll() is None:test.kill();test.wait(timeout=2)
        if fd is not None:os.close(fd)
        if w is not None:P["clean"](w,cg)
        addr.unlink(missing_ok=True)
def serve(s):
    witness=R["role_context"]("coordinator");need(P["peer_uid"](s)==1000,"PUBLIC_UID")
    m=R["manifest"]();d=time.monotonic()+30;q=public_request(R["recv"](s,d),m)
    R["send"](s,{"status":"COORDINATOR_READY","nonce":q["nonce"],"witness":witness},d)
    need(R["recv"](s,d)=={"op":"ack","nonce":q["nonce"]},"PUBLIC_ACK")
    need(R["manifest"]()==m,"GRANT_DRIFT")
    A["state_dir"](STATE);state=STATE/q["campaign"]
    try:state.mkdir(mode=0o700)
    except FileExistsError:pass
    A["state_dir"](state);ledger=A["Campaign"](state,m)
    try:
        i=ledger.begin(q["fixture"],q["repeat"],q["nonce"],int(time.time()))
        out=state/f"case-{i}";out.mkdir(mode=0o700)
        proof,result=execute(q,m,out);ledger.verified_pass(i,q["nonce"],proof)
        R["send"](s,result,d)
    finally:ledger.close()
def main():
    if not LIVE_COORDINATOR_PROFILE_ENABLED:raise SystemExit("LIVE_COORDINATOR_PROFILE_DISABLED")
    if sys.argv[1:]==["--serve"]:
        with socket.socket(fileno=os.dup(0)) as s:serve(s)
    elif len(sys.argv)==3 and sys.argv[1]=="--exec-supervisor":exec_supervisor(int(sys.argv[2]))
    else:raise SystemExit("FIXED_MODE")
if __name__=="__main__":main()

