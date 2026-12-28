#!/usr/bin/python3
"""CPU-only managed capsule candidate. No GPU or arbitrary execution."""
import hashlib,json,os,pathlib,re,runpy,socket,stat,struct,subprocess,sys,time
ROOT=pathlib.Path(__file__).resolve().parent
NATIVE_ROOT=pathlib.Path("/opt/aeqh-native/e28-cpu-capsule")
C=runpy.run_path(str(ROOT/"capsule.py"),run_name="e28_cpu_protocol")
need=C["require"]
def frame(s,deadline,cap=65536):
    v=json.loads(C["read_line"](s,cap,deadline),object_pairs_hook=C["strict_pairs"])
    need(isinstance(v,dict),"RESPONSE_SCHEMA")
    return v
def request(s,q,deadline):
    C["send"](s,q,deadline)
def validate_result(v,q,e):
    need(set(v)=={"status","nonce","fixture","count","output_i64le","sha256","gpu_invoked","live_authorized","production_ready"},"RESULT_SCHEMA")
    need(v["status"]=="CPU_REHEARSAL_ONLY" and v["fixture"]==q["fixture"] and v["nonce"]==q["nonce"],"RESULT_BINDING")
    need(v["gpu_invoked"] is False and v["live_authorized"] is False and v["production_ready"] is False,"RESULT_SCOPE")
    need(type(v["count"]) is int and v["count"]==e["output_elements"],"RESULT_COUNT")
    hx=v["output_i64le"];need(isinstance(hx,str) and len(hx)==16*v["count"] and re.fullmatch("[0-9a-f]+",hx),"RESULT_BYTES")
    need(hashlib.sha256(bytes.fromhex(hx)).hexdigest()==v["sha256"]==q["expected_sha256"],"RESULT_HASH")
def proc(pid):
    base=pathlib.Path("/proc")/str(pid)
    try:
        a=(base/"stat").read_text().rsplit(") ",1)[1].split()
        group=(base/"cgroup").read_text().splitlines()
        uid=int(next(x for x in (base/"status").read_text().splitlines() if x.startswith("Uid:")).split()[1])
        b=(base/"stat").read_text().rsplit(") ",1)[1].split()
        need(a[19]==b[19] and len(group)==1 and group[0].startswith("0::/"),"PROC_IDENTITY")
        return {"pid":pid,"ppid":int(a[1]),"uid":uid,"start_ticks":int(a[19]),"cgroup":group[0][3:]}
    except (FileNotFoundError,ProcessLookupError):return None
def boot():return pathlib.Path("/proc/sys/kernel/random/boot_id").read_text().strip()
def no_driver_scope():
    need(os.getuid()==os.geteuid()==1000,"OWNER_UID")
    # Device paths must genuinely be absent; permission errors remain a fault.
    need(not any(pathlib.Path(p).exists() for p in ("/dev/nvidia0","/dev/nvidiactl","/dev/nvidia-uvm","/dev/kvm")),"CPU_DEVICE_SCOPE")
    # The unit explicitly masks /run/user with InaccessiblePaths. EACCES is
    # expected and is not evidence of a visible user-manager bus.
    try:
        visible=pathlib.Path("/run/user/1000/bus").exists()
    except PermissionError:
        visible=False
    need(not visible,"CPU_USER_BUS_SCOPE")
def immutable_native():
    need(ROOT==NATIVE_ROOT,"NATIVE_ROOT")
    for path in (NATIVE_ROOT,NATIVE_ROOT.parent,NATIVE_ROOT.parent.parent,NATIVE_ROOT/"capsule.py",NATIVE_ROOT/"managed.py",NATIVE_ROOT/"stage2-matrix.py",NATIVE_ROOT/"e28-matrix-v1.json"):
        s=path.lstat();need(s.st_uid==0 and not s.st_mode & 0o222 and not stat.S_ISLNK(s.st_mode) if path.parent==NATIVE_ROOT else s.st_uid==0 and not s.st_mode & 0o022 and not stat.S_ISLNK(s.st_mode),"IMMUTABLE_CUSTODY")
def witness(child,native):
    p=proc(os.getpid());ch=proc(child.pid)
    need(p and ch and ch["ppid"]==p["pid"] and p["uid"]==ch["uid"]==1000 and p["cgroup"]==ch["cgroup"],"CHILD_SCOPE")
    cg=pathlib.Path("/sys/fs/cgroup")/p["cgroup"].lstrip("/")
    st=cg.stat()
    inv=os.environ.get("INVOCATION_ID","")
    if native:
        need(re.fullmatch("[0-9a-f]{32}",inv) and inv!="0"*32 and p["cgroup"].startswith("/system.slice/") and re.fullmatch(r"aeqh-e28-cpu@[^/]+\.service",cg.name),"NATIVE_INVOCATION")
        need("populated 1" in (cg/"cgroup.events").read_text().splitlines(),"CGROUP_POPULATED")
    return {"mode":"native-cpu" if native else "offline-local","boot":boot(),"invocation":inv if native else None,"cgroup":p["cgroup"],"inode":[st.st_dev,st.st_ino],"parent":p,"child":ch}
def remaining(deadline):
    v=deadline-time.monotonic();need(v>0,"DEADLINE");return v
def serve(s,native=False,worker_fault=None):
    # Fault injection is available only via the local Python test function.
    need(not native or worker_fault is None,"NATIVE_FAULT_INJECTION")
    deadline=time.monotonic()+5
    q=C["decode"](C["read_line"](s,512,deadline));reg=C["registry"]();_,e=C["bind"](q,reg)
    a,b=socket.socketpair()
    child=None
    try:
        args=["/usr/bin/python3","-I","-B",str(ROOT/"managed.py"),"--child-native" if native else "--child-offline"]
        if worker_fault:args=["/usr/bin/python3","-I","-B",str(ROOT/"test-child.py"),worker_fault]
        child=subprocess.Popen(args,stdin=b,stdout=b,stderr=subprocess.DEVNULL,env={"PATH":"/usr/bin:/bin","LC_ALL":"C","CUDA_VISIBLE_DEVICES":""},close_fds=True)
        b.close();request(a,q,deadline)
        ready=frame(a,deadline,512)
        need(ready=={"status":"READY_CPU_ONLY","nonce":q["nonce"],"fixture":q["fixture"],"manifest_sha256":C["MANIFEST_SHA"],"live_authorized":False},"CHILD_READY")
        w=witness(child,native)
        C["send"](s,{"status":"MANAGED_READY_CPU_ONLY","nonce":q["nonce"],"fixture":q["fixture"],"witness":w},deadline)
        need(C["read_line"](s,80,deadline)==("GO "+q["nonce"]+"\n").encode(),"GRANT_REQUIRED")
        s.setblocking(False)
        try:
            try:extra=s.recv(1)
            except BlockingIOError:extra=None
            need(extra is None,"OUTER_TRAILING_OR_EOF")
        finally:s.setblocking(True)
        need(proc(child.pid)==w["child"] and proc(os.getpid())==w["parent"] and boot()==w["boot"],"PREGRANT_IDENTITY")
        a.settimeout(remaining(deadline));a.sendall(("GO "+q["nonce"]+"\n").encode())
        result=frame(a,deadline);validate_result(result,q,e)
        a.settimeout(remaining(deadline));need(a.recv(1)==b"","CHILD_TRAILING")
        code=child.wait(timeout=remaining(deadline));need(code==0,"CHILD_NONZERO")
        now=proc(child.pid);need(now is None or now["start_ticks"]!=w["child"]["start_ticks"],"CHILD_REAP_UNVERIFIED")
        C["send"](s,{"status":"MANAGED_CPU_RESULT_PENDING_OUTER_CLEANUP","nonce":q["nonce"],"result":result,"child_exit":0,"child_reaped":True,"witness":w,"live_authorized":False},deadline)
    finally:
        a.close();b.close()
        if child is not None and child.poll() is None:
            child.kill();child.wait(timeout=1)
def main():
    mode=sys.argv[1:]
    if mode==["--serve-native"]:
        no_driver_scope();immutable_native()
        with socket.socket(fileno=os.dup(0)) as s:serve(s,native=True)
    elif mode==["--child-native"]:
        no_driver_scope();immutable_native()
        with socket.socket(fileno=os.dup(0)) as s:C["serve"](s,C["registry"]())
    elif mode==["--child-offline"]:
        # Pure CPU local rehearsal, never a native witness.
        with socket.socket(fileno=os.dup(0)) as s:C["serve"](s,C["registry"]())
    else:raise SystemExit("FIXED_MODE")
if __name__=="__main__":main()

