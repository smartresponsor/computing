#!/usr/bin/python3
"""Independent native CPU capsule verification; no GPU operations."""
import hashlib,json,os,pathlib,re,runpy,socket,stat,subprocess,time,uuid
ROOT=pathlib.Path(__file__).resolve().parent
M=runpy.run_path(str(ROOT/"managed.py"),run_name="native_client_contract")
C=M["C"];need=C["require"]
SOCKET=pathlib.Path("/run/aeqh-e28-cpu.sock")
PROPS=("Id","MainPID","InvocationID","ControlGroup","KillMode","SendSIGKILL","Delegate","Restart","RuntimeMaxUSec","TimeoutStopUSec","PrivateDevices","DevicePolicy","NoNewPrivileges","ProtectHome","TasksMax")
def props(unit):
    r=subprocess.run(["/usr/bin/systemctl","show","--no-pager",*("--property="+p for p in PROPS),"--",unit],capture_output=True,text=True,timeout=2,check=True)
    result=dict(row.split("=",1) for row in r.stdout.splitlines())
    need(set(result)==set(PROPS),"MANAGER_PROPERTIES")
    return result
def verify_identity(w):
    need(w["mode"]=="native-cpu" and w["boot"]==M["boot"]() and re.fullmatch("[0-9a-f]{32}",w["invocation"]),"NATIVE_WITNESS")
    g=w["cgroup"];cg=pathlib.Path("/sys/fs/cgroup")/g.lstrip("/")
    need(g.startswith("/system.slice/") and cg.resolve()==cg and re.fullmatch(r"aeqh-e28-cpu@[^/]+\.service",cg.name),"CGROUP_SCOPE")
    s=cg.stat();need([s.st_dev,s.st_ino]==w["inode"],"CGROUP_INODE")
    p=props(cg.name)
    fixed={"Id":cg.name,"MainPID":str(w["parent"]["pid"]),"InvocationID":w["invocation"],"ControlGroup":g,"KillMode":"control-group","SendSIGKILL":"yes","Delegate":"no","Restart":"no","RuntimeMaxUSec":"8s","TimeoutStopUSec":"1s","PrivateDevices":"yes","DevicePolicy":"closed","NoNewPrivileges":"yes","ProtectHome":"tmpfs","TasksMax":"8"}
    need(p==fixed,"MANAGER_CONTRACT")
    need("populated 1" in (cg/"cgroup.events").read_text().splitlines(),"CGROUP_EMPTY")
    for member in (w["parent"],w["child"]):
        need(member["uid"]==1000 and member["cgroup"]==g and M["proc"](member["pid"])==member,"PROC_WITNESS")
    need(w["child"]["ppid"]==w["parent"]["pid"],"CHILD_PARENT")
    return cg
def cleanup(w,cg):
    deadline=time.monotonic()+4
    while time.monotonic()<deadline:
        if cg.exists():
            s=cg.stat();need([s.st_dev,s.st_ino]==w["inode"],"CGROUP_REPLACED")
            empty="populated 0" in (cg/"cgroup.events").read_text().splitlines()
        else:empty=True
        gone=[]
        for member in (w["parent"],w["child"]):
            p=M["proc"](member["pid"]);gone.append(p is None or p["start_ticks"]!=member["start_ticks"])
        if empty and all(gone):return "empty" if cg.exists() else "removed"
        time.sleep(.05)
    raise ValueError("OUTER_CLEANUP_UNVERIFIED")
def case(id,grant=True):
    r=C["registry"]();q={"version":1,"op":"cpu-rehearse","nonce":uuid.uuid4().hex,"fixture":id,"expected_sha256":r[2][id]["y_sha256"]}
    st=SOCKET.lstat();need(stat.S_ISSOCK(st.st_mode) and st.st_uid==0 and st.st_gid==1000 and stat.S_IMODE(st.st_mode)==0o660,"SOCKET_CUSTODY")
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
        s.settimeout(2);s.connect(str(SOCKET))
        deadline=time.monotonic()+7;C["send"](s,q,deadline)
        ready=M["frame"](s,deadline);need(ready["status"]=="MANAGED_READY_CPU_ONLY" and ready["nonce"]==q["nonce"] and ready["fixture"]==id,"READY_BINDING")
        w=ready["witness"];cg=verify_identity(w)
        if not grant:
            s.shutdown(socket.SHUT_WR);need(s.recv(1)==b"","DISCONNECT_RESULT")
        else:
            s.sendall(("GO "+q["nonce"]+"\n").encode())
            result=M["frame"](s,deadline)
            need(result["status"]=="MANAGED_CPU_RESULT_PENDING_OUTER_CLEANUP" and result["witness"]==w and result["nonce"]==q["nonce"] and result["child_exit"]==0 and result["child_reaped"] is True and result["live_authorized"] is False,"TERMINAL_WITNESS")
            M["validate_result"](result["result"],q,r[2][id]);need(s.recv(1)==b"","TRAILING_EOF")
    return {"fixture":id,"status":"CPU_CASE_PASS" if grant else "DISCONNECT_CLEANUP_PASS","cgroup_state":cleanup(w,cg),"gpu_invoked":False,"live_authorized":False}
if __name__=="__main__":
    import sys
    need(sys.argv[1:]==["--qualify"] and os.getuid()==1000,"MODE")
    out=[]
    for id,grant in (("e28-ternary-first",True),("s2-ternary-b31",True),("e28-ternary-first",False)):
        out.append(case(id,grant));time.sleep(.25)
    print(json.dumps({"status":"E28_NATIVE_CPU_CAPSULE_PASS_NO_GPU","cases":out},sort_keys=True))

