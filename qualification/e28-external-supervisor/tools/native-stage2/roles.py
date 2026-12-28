#!/usr/bin/python3
"""Fixed native role-isolation CPU proof. No GPU, shell, external inputs or production activation."""
import json,os,pathlib,re,socket,struct,subprocess,sys,time,pwd,stat,hashlib
ROOT=pathlib.Path(__file__).resolve().parent
NATIVE_ROOT=pathlib.Path("/opt/aeqh-native/e28-role-proof")
PREFIX="aeqh-e28-gpu-"
USERS={r:"aeqh-e28-"+r for r in ("coordinator","sensor","worker")}
CAP=8192
MODES={"pass","sensor-fault","disconnect"}
DEVICE_PATHS=("/dev/nvidia0","/dev/nvidiactl","/dev/nvidia-uvm","/dev/kvm")
def need(ok,reason):
    if not ok:raise ValueError(reason)
def unique(items):
    x={}
    for k,v in items:need(k not in x,"DUPLICATE_FIELD");x[k]=v
    return x
def send(s,v,deadline):
    b=(json.dumps(v,sort_keys=True,separators=(",",":"))+"\n").encode();need(len(b)<=CAP,"FRAME_LIMIT")
    s.settimeout(left(deadline));s.sendall(b)
def left(deadline):
    t=deadline-time.monotonic();need(t>0,"DEADLINE");return t
def recv(s,deadline):
    a=bytearray()
    while len(a)<CAP:
        s.settimeout(left(deadline));b=s.recv(1);need(b,"EOF");a.extend(b)
        if b==b"\n":
            q=json.loads(a,object_pairs_hook=unique);need(isinstance(q,dict),"FRAME_TYPE");return q
    raise ValueError("FRAME_LIMIT")
def uid(role):return pwd.getpwnam(USERS[role]).pw_uid
def peer_uid(s):
    pid,u,g=struct.unpack("3i",s.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12));need(pid>1 and u>=0 and g>=0,"PEER_IDENTITY");return u
def nonce(n):return isinstance(n,str) and re.fullmatch("[0-9a-f]{32}",n) and n!="0"*32
def check_scope(role):
    need(ROOT==NATIVE_ROOT and os.getuid()==os.geteuid()==uid(role),"ROLE_UID")
    for p in (NATIVE_ROOT,NATIVE_ROOT.parent,NATIVE_ROOT.parent.parent,ROOT/"native-proof.py"):
        s=p.lstat();need(s.st_uid==0 and not s.st_mode&0o022 and not stat.S_ISLNK(s.st_mode),"ROOT_CUSTODY")
    need(not any(pathlib.Path(p).exists() for p in DEVICE_PATHS),"CPU_DEVICE_SCOPE")
    try:bus=pathlib.Path("/run/user/1000/bus").exists()
    except PermissionError:bus=False
    need(not bus,"USER_BUS_SCOPE")
def proc(pid):
    p=pathlib.Path("/proc")/str(pid)
    try:
        a=(p/"stat").read_text().rsplit(") ",1)[1].split()
        group=(p/"cgroup").read_text().splitlines()
        u=int(next(x for x in (p/"status").read_text().splitlines() if x.startswith("Uid:")).split()[1])
        b=(p/"stat").read_text().rsplit(") ",1)[1].split()
        need(a[19]==b[19] and len(group)==1 and group[0].startswith("0::/"),"PROC_IDENTITY")
        return {"pid":pid,"uid":u,"start_ticks":int(a[19]),"cgroup":group[0][3:]}
    except (FileNotFoundError,ProcessLookupError):return None
def boot():return pathlib.Path("/proc/sys/kernel/random/boot_id").read_text().strip()
def identity(role):
    p=proc(os.getpid());need(p and p["uid"]==uid(role),"SELF_IDENTITY")
    g=pathlib.Path("/sys/fs/cgroup")/p["cgroup"].lstrip("/")
    need(g.resolve()==g and re.fullmatch(PREFIX+role+r"@[^/]+\.service",g.name),"SELF_CGROUP")
    st=g.stat();inv=os.environ.get("INVOCATION_ID","");need(nonce(inv),"INVOCATION")
    return {"role":role,"boot":boot(),"invocation":inv,"member":p,"inode":[st.st_dev,st.st_ino]}
def verify(w,role):
    need(w["role"]==role and w["boot"]==boot() and nonce(w["invocation"]),"WITNESS")
    p=w["member"];need(p["uid"]==uid(role) and proc(p["pid"])==p,"ROLE_PROC")
    cg=pathlib.Path("/sys/fs/cgroup")/p["cgroup"].lstrip("/")
    need(cg.resolve()==cg and cg.as_posix().startswith("/sys/fs/cgroup/system.slice/") and re.fullmatch(PREFIX+role+r"@[^/]+\.service",cg.name),"ROLE_CGROUP")
    st=cg.stat();need([st.st_dev,st.st_ino]==w["inode"] and "populated 1" in (cg/"cgroup.events").read_text().splitlines(),"CGROUP_CUSTODY")
    expected={"Id":cg.name,"MainPID":str(p["pid"]),"InvocationID":w["invocation"],"ControlGroup":p["cgroup"],"User":USERS[role],"KillMode":"control-group","SendSIGKILL":"yes","Delegate":"no","Restart":"no","PrivateDevices":"yes","DevicePolicy":"closed","NoNewPrivileges":"yes","ProtectHome":"tmpfs"}
    result=subprocess.run(["/usr/bin/systemctl","show","--no-pager",*("--property="+k for k in expected),"--",cg.name],capture_output=True,text=True,timeout=2,check=True)
    need(dict(x.split("=",1) for x in result.stdout.splitlines())==expected,"MANAGER_CONTRACT")
    devices=subprocess.run(["/usr/bin/systemctl","show","--no-pager","--property=DeviceAllow","--value","--",cg.name],capture_output=True,text=True,timeout=2,check=True).stdout.splitlines()
    allowed=set() if role=="coordinator" else {"/dev/nvidia0 rw","/dev/nvidiactl rw","/dev/nvidia-uvm rw"}
    devices=[v for v in devices if v]
    need(set(devices)==allowed and len(devices)==len(allowed),"DEVICE_ALLOWLIST")
    return cg
def clean(w,cg):
    end=time.monotonic()+4
    while time.monotonic()<end:
        p=proc(w["member"]["pid"]);gone=p is None or p["start_ticks"]!=w["member"]["start_ticks"]
        if cg.exists():
            st=cg.stat();need([st.st_dev,st.st_ino]==w["inode"],"CGROUP_REPLACED")
            empty="populated 0" in (cg/"cgroup.events").read_text().splitlines()
        else:empty=True
        if gone and empty:return "empty" if cg.exists() else "removed"
        time.sleep(.05)
    raise ValueError("NATIVE_CLEANUP_UNVERIFIED")
def path(role):return pathlib.Path("/run")/(PREFIX+role+".sock")
def request(q):
    need(set(q)=={"op","mode","nonce"} and q["op"]=="qualify-role-isolation" and q["mode"] in MODES and nonce(q["nonce"]),"PUBLIC_REQUEST")
    return q
def role_request(q,role):
    need(set(q)=={"op","role","mode","nonce"} and q["op"]=="bind" and q["role"]==role and q["mode"] in MODES and nonce(q["nonce"]),"PRIVATE_REQUEST")
    return q
def role_body(s,role,q,deadline):
    # Only fixed arithmetic on supplied constant fixture; synthetic signal.
    n=q["nonce"];v=recv(s,deadline)
    if role=="sensor":
        need(v=={"op":"observe","nonce":n},"SENSOR_GRANT")
        send(s,{"status":"SYNTHETIC_SENSOR","nonce":n,"safe":q["mode"]!="sensor-fault"},deadline)
        need(recv(s,deadline)=={"op":"stop","nonce":n},"SENSOR_STOP")
        send(s,{"status":"SENSOR_STOPPED","nonce":n},deadline)
    else:
        need(v=={"op":"grant","nonce":n},"WORKER_GRANT")
        need(q["mode"]=="pass","WORKER_GRANT_BLOCKED")
        x=(10,-20,30,127);rows=((1,-1,0,1),(-1,-1,1,0))
        y=[sum(a*b for a,b in zip(x,row)) for row in rows]
        raw=struct.pack("<qq",*y)
        send(s,{"status":"CPU_ONLY_RESULT","nonce":n,"values":y,"sha256":hashlib.sha256(raw).hexdigest(),"gpu_invoked":False},deadline)
def serve_role(s,role):
    check_scope(role);need(peer_uid(s)==uid("coordinator"),"PRIVATE_UID")
    d=time.monotonic()+7;q=role_request(recv(s,d),role)
    send(s,{"status":"ROLE_READY","nonce":q["nonce"],"witness":identity(role)},d)
    try:role_body(s,role,q,d)
    except ValueError as e:
        if str(e)=="EOF":return
        raise
def role_connect(role,q,d):
    p=path(role);st=p.lstat()
    need(stat.S_ISSOCK(st.st_mode) and st.st_uid==0 and st.st_gid==pwd.getpwnam(USERS["coordinator"]).pw_gid and stat.S_IMODE(st.st_mode)==0o660,"PRIVATE_SOCKET_CUSTODY")
    s=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
    try:
        s.settimeout(left(d));s.connect(str(p))
        send(s,dict(op="bind",role=role,mode=q["mode"],nonce=q["nonce"]),d)
        ready=recv(s,d);need(ready["status"]=="ROLE_READY" and ready["nonce"]==q["nonce"],"ROLE_READY")
        w=ready["witness"];cg=verify(w,role)
        return s,w,cg
    except BaseException:s.close();raise
def execute(q):
    d=time.monotonic()+10;n=q["nonce"];roles={};cleanups={};result=None;granted=False
    try:
        for role in ("sensor","worker"):roles[role]=role_connect(role,q,d)
        s,sw,sc=roles["sensor"];w,ww,wc=roles["worker"]
        send(s,{"op":"observe","nonce":n},d)
        sample=recv(s,d);need(sample=={"status":"SYNTHETIC_SENSOR","nonce":n,"safe":q["mode"]!="sensor-fault"},"SENSOR_PROTOCOL")
        if q["mode"]=="pass":
            need(sample["safe"] is True,"SENSOR_FAULT");verify(ww,"worker")
            send(w,{"op":"grant","nonce":n},d);granted=True
            result=recv(w,d);need(result=={"status":"CPU_ONLY_RESULT","nonce":n,"values":[157,40],"sha256":"c684e89b05e7006741978aaa987b4d88d0302adb6a1e21726b112eed40139eee","gpu_invoked":False},"NUMERICAL_RESULT")
            w.settimeout(left(d));need(w.recv(1)==b"","WORKER_TRAILING")
        else:
            # No grant: close worker transport to exercise cancellation.
            w.shutdown(socket.SHUT_WR);w.settimeout(left(d));need(w.recv(1)==b"","PREGO_RESULT")
        send(s,{"op":"stop","nonce":n},d);need(recv(s,d)=={"status":"SENSOR_STOPPED","nonce":n},"SENSOR_STOP")
        s.settimeout(left(d));need(s.recv(1)==b"","SENSOR_TRAILING")
    finally:
        for sock,_,_ in roles.values():sock.close()
        for role,(_,wit,cg) in roles.items():cleanups[role]=clean(wit,cg)
    need(set(cleanups)=={"sensor","worker"},"ROLE_CLEANUP")
    return {"status":"CPU_ROLE_PROOF_PASS" if granted else "CPU_PREGO_DENIAL_PASS","nonce":n,"grant":granted,"roles":{k:v[1] for k,v in roles.items()},"cleanups":cleanups,"gpu_invoked":False,"live_authorized":False}
def serve_coordinator(s):
    check_scope("coordinator");need(peer_uid(s)==1000,"PUBLIC_UID")
    d=time.monotonic()+15;q=request(recv(s,d));n=q["nonce"]
    send(s,{"status":"COORDINATOR_READY","nonce":n,"witness":identity("coordinator")},d)
    need(recv(s,d)=={"op":"ack","nonce":n},"ACK")
    send(s,execute(q),d)
def main():
    modes=sys.argv[1:];need(len(modes)==1 and modes[0] in ("--coordinator","--sensor","--worker"),"FIXED_MODE")
    with socket.socket(fileno=os.dup(0)) as s:
        if modes[0]=="--coordinator":serve_coordinator(s)
        else:serve_role(s,modes[0][2:])
if __name__=="__main__":main()

