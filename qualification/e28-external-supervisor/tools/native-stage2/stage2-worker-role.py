#!/usr/bin/python3
"""Private Stage2 worker role and relay; installation/activation held."""
import hashlib,json,os,pathlib,pwd,re,select,socket,stat,struct,subprocess,sys,time,runpy,fcntl
ROOT=pathlib.Path(__file__).resolve().parent
W=runpy.run_path(str(ROOT/"worker-contract.py"));A=W["A"]
P=runpy.run_path(str(ROOT/"roles.py"));need=W["need"]
LIVE_ROLE_PROFILE_ENABLED=False
SUPERVISOR_SHA="59b199b27ee218be079405060c3c15d283af3bd74c1e15f6bcb992b8edfed92e"
NATIVE_ROOT=pathlib.Path("/opt/aeqh-native/e28-gpu-capsule")
WORKER_STATE=pathlib.Path("/var/lib/aeqh-e28-worker")
COORD_STATE=pathlib.Path("/var/lib/aeqh-e28-coordinator")
CAP=65536
def left(d):
    t=d-time.monotonic();need(t>0,"DEADLINE");return t
def raw_line(s,d,cap):
    b=bytearray()
    while len(b)<cap:
        s.settimeout(left(d));x=s.recv(1);need(x,"EOF");b.extend(x)
        if x==b"\n":return bytes(b)
    raise ValueError("FRAME_CAP")
def recv(s,d):return W["read_json"](raw_line(s,d,CAP))
def send(s,q,d):
    b=A["encode"](q);need(len(b)<=CAP,"FRAME_CAP");s.settimeout(left(d));s.sendall(b)
def role_context(role):
    need(ROOT==NATIVE_ROOT and os.getuid()==os.geteuid()==P["uid"](role),"ROLE_UID")
    p=ROOT/"grant.json";st=p.lstat();need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022 and st.st_nlink==1,"ROOT_GRANT")
    return P["identity"](role)
def manifest():
    p=ROOT/"grant.json";st=p.lstat();need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022 and st.st_size<=8192,"GRANT_CUSTODY")
    return A["parse"](p.read_bytes(),W["registry"](),P["boot"](),int(time.time()),W["WORKER_SHA"],SUPERVISOR_SHA)
def quiet(s):
    s.setblocking(False)
    try:
        try:x=s.recv(1)
        except BlockingIOError:x=None
        need(x is None,"UNSOLICITED_OR_EOF")
    finally:s.setblocking(True)
def read_eof(s,d):
    b=bytearray()
    while True:
        s.settimeout(left(d));x=s.recv(min(4096,W["MAX_WIRE"]+1-len(b)))
        if not x:return bytes(b)
        b.extend(x);need(len(b)<=W["MAX_WIRE"],"WIRE_CAP")
def exec_fd(fd,full,inv):
    need(LIVE_ROLE_PROFILE_ENABLED,"ROLE_HOLD")
    role_context("worker");need(inv==os.environ.get("INVOCATION_ID"),"INVOCATION")
    st=os.fstat(fd);need(st.st_size==W["WORKER_BYTES"],"FD_SIZE")
    seals=fcntl.F_SEAL_WRITE|fcntl.F_SEAL_GROW|fcntl.F_SEAL_SHRINK|fcntl.F_SEAL_SEAL
    need(fcntl.fcntl(fd,fcntl.F_GET_SEALS)==seals,"FD_SEALS")
    os.lseek(fd,0,os.SEEK_SET);h=hashlib.sha256()
    while c:=os.read(fd,65536):h.update(c)
    need(h.hexdigest()==W["WORKER_SHA"],"FD_PIN");os.lseek(fd,0,os.SEEK_SET)
    os.execve(fd,["e28-worker","--e28-stage2-full-candidate" if full else "--e28-stage2-inline-candidate"],{"PATH":"/usr/bin:/bin","LC_ALL":"C","INVOCATION_ID":inv})
def serve(s):
    wit=role_context("worker");need(P["peer_uid"](s)==P["uid"]("coordinator"),"PRIVATE_PEER")
    d=time.monotonic()+7;q=recv(s,d);m=manifest();job,e,full=W["bind"](q,m,W["registry"]())
    W["reserve"](WORKER_STATE,q)
    fd=W["sealed_elf"](ROOT/"stage2-worker",W["WORKER_SHA"],W["WORKER_BYTES"])
    a,b=socket.socketpair();child=None
    try:
        child=subprocess.Popen(["/usr/bin/python3","-I","-B",str(ROOT/"stage2-worker-role.py"),"--exec-fd",str(fd),"full" if full else "inline",wit["invocation"]],stdin=b,stdout=b,stderr=subprocess.PIPE,pass_fds=(fd,),env={"PATH":"/usr/bin:/bin","LC_ALL":"C","INVOCATION_ID":wit["invocation"]})
        b.close();a.settimeout(left(d));a.sendall(job)
        need(raw_line(a,d,16)==b"READY\n","WORKER_READY")
        member=P["proc"](child.pid);need(member and member["uid"]==wit["member"]["uid"] and member["cgroup"]==wit["member"]["cgroup"],"CHILD_SCOPE")
        send(s,{"status":"WORKER_READY","nonce":q["nonce"],"witness":wit,"child":member},d)
        need(recv(s,d)=={"op":"grant","nonce":q["nonce"]},"GRANT")
        need(manifest()==m and P["proc"](child.pid)==member,"PREGRANT_IDENTITY")
        quiet(a);a.settimeout(left(d));a.sendall(b"GO\n")
        wire=read_eof(a,d);raw=W["exact_wire"](wire,job,e,full)
        need(child.wait(timeout=left(d))==0 and child.stderr.read(1)==b"","WORKER_EXIT")
        p=P["proc"](child.pid);need(p is None or p["start_ticks"]!=member["start_ticks"],"WORKER_REAP")
        send(s,{"status":"WORKER_RESULT_PENDING_OUTER_CLEANUP","nonce":q["nonce"],"witness":wit,"child":member,"exit":0,"wire":wire.decode("ascii"),"output_sha256":hashlib.sha256(raw).hexdigest()},d)
    finally:
        a.close();b.close();os.close(fd)
        if child is not None and child.poll() is None:
            child.kill();child.wait(timeout=1)
        if child is not None and child.stderr is not None:child.stderr.close()
def main():
    if not LIVE_ROLE_PROFILE_ENABLED:raise SystemExit("LIVE_WORKER_ROLE_DISABLED")
    if sys.argv[1:]==["--serve"]:
        with socket.socket(fileno=os.dup(0)) as s:serve(s)
    elif len(sys.argv)==5 and sys.argv[1]=="--exec-fd" and sys.argv[3] in ("inline","full"):
        exec_fd(int(sys.argv[2]),sys.argv[3]=="full",sys.argv[4])
    else:raise SystemExit("FIXED_MODE")
if __name__=="__main__":main()

