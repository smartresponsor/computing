#!/usr/bin/python3
"""One owner-only, exact E29 two-pair profile switch. No compute at activation."""
import hashlib,json,os,pathlib,stat,subprocess,sys,tempfile,time,uuid
ROOT=pathlib.Path("/opt/aeqh-native/e28-gpu-capsule")
SRC=pathlib.Path("/home/alex/smartresponse/e29-pilot-activation.pZ90as")
BOOT="f6043cc4-c37a-4120-9510-5726b556900d"
OLD={
"grant.json":"926c8ceea0fcd967688d062df7515bdbf82bd254d1e98da72bef565d99d6460e",
"admission.py":"91f3bbe470229fbf08fc60706dcbed8d7de84eb7f6e4133eb14efa5a066b83ac",
"worker-contract.py":"2aa138c444f4e3849a6a71760798486941a9bb311582a7b0bbf5234298bf7871",
"stage2-worker-role.py":"cc576c6f0d0aebd37ef32a52bdc5d999acd82f6331ff3228f4663acc2d3d14f1",
"stage2-coordinator.py":"886d38ae19cdde2bc6370395cd5bd8096a828c3663ade48075674e6b2531ec38",
"stage2-worker":"f7d5059de9de746c42aee399362cc53b6881c8a5c72a99f4b844e256ee6a149e",
"stage2-supervisor":"cfe3f37c14fe99562a61e53d701b3f12a0725a475b1097ce4b91bab40ea06e89",
}
STABLE={
"e28-matrix-v1.json":"e0de07f36eb16543e3f4f43b9ca34ff8610c764e99778f376c0e5b269573433a",
"stage2-private-worker-relay.py":"86f31299d4d247d1e1cc54ae74582d3ae30da79cd59e3491959a16a73d92596f",
"roles.py":"5d39a0e6b9ca8ce833a25e8f02197e9270605992b6a93035a677e22e17a279f2",
"sensor-contract.py":"15423926fe3af57eb2acd6dd8f11c5be44dfa706d07b714f9f5fb03adf151012",
"stage0-preflight.py":"d405ddd35c7342c804ff81d6a8c12b15aa17f1a5924f4ff9ee6e467a29b61e3c",
"stage2-sensor-role.py":"9de1f9ddb3bcb56c1cbfbc8812a13fd9202bc6e66214357a2ffb482d9f4b06ce",
}
NEW={
"admission.py":"8c1768a27a45a36ac9080cfd87b62c6884cbe22d204fa8c899ef5c2ed5df2b39",
"worker-contract.py":"8ea25e673c7e46f9042cb243d48d0e2e17aa6bf68424474c45cd532a0d4f6a9c",
"stage2-worker-role.py":"4929f38311d809632ad430f63bb30dc094c6c57635c16f203f3bf7165a580c07",
"stage2-coordinator.py":"bd9bb4a5d47d1b153040a17b144b2e1abbd3a60694aa12e4e85455ad5a44cbe3",
"stage2-worker":"9f6b3a856815a5ae3f1b4230cdbd3112831ac32e9c58c9f6e0d038e7e7974b1d",
"stage2-supervisor":"03720353f865586474788f2fb65470db44b9221212e929bf8be3a779773b77d3",
"e29-private-worker-relay.py":"c7ec1819876cbd826e2f3ac3530c5462948adfbced0d7f62a293602fd2ca0849",
"e29-pair-wire.py":"7fe77c688ea4313ea7b3e94654381fe1c0aa6f695b1ee1aa62f09f3f45f4390e",
"e29-timing-contract.py":"a4d7b4b5bcabb4e27c0922d53deec980335521394a69cb195ce3cb867b1dd4b2",
}
ADDITIONS=set(NEW)-set(OLD)
CASE_SHA="810724cd81d79d7ed2adb2849906539b13bb687ffc9d97f1dbb6db7fa4cb7820"
SOCKETS=tuple("aeqh-e28-gpu-"+r+".socket" for r in ("coordinator","sensor","worker"))
HISTORY=(("fe51ba66aa6f4b469f87071fcf65f696",6),("ab99e7a0df6347f18fa6caaa50a1ff2e",42))
def need(ok,why):
    if not ok:raise RuntimeError(why)
def digest(data):return hashlib.sha256(data).hexdigest()
def directory(path,uid):
    st=path.lstat();need(stat.S_ISDIR(st.st_mode) and st.st_uid==uid and not st.st_mode&0o022 and path.resolve()==path,"DIRECTORY_CUSTODY:"+str(path))
    return os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC)
def read(d,name,uid,pin=None,cap=16_000_000):
    fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC,dir_fd=d)
    with os.fdopen(fd,"rb") as f:
        a=os.fstat(f.fileno());need(stat.S_ISREG(a.st_mode) and a.st_uid==uid and a.st_nlink==1 and 0<a.st_size<=cap and not a.st_mode&0o022,"FILE_CUSTODY:"+name)
        raw=f.read(cap+1);b=os.fstat(f.fileno())
        need(len(raw)==a.st_size and (a.st_dev,a.st_ino,a.st_size,a.st_ctime_ns)==(b.st_dev,b.st_ino,b.st_size,b.st_ctime_ns) and (pin is None or digest(raw)==pin),"FILE_PIN:"+name)
        return raw,(a.st_uid,a.st_gid,stat.S_IMODE(a.st_mode))
def json_state(path):
    d=directory(path.parent,989)
    try:
        raw,meta=read(d,path.name,989,cap=1_000_000);need(meta[2]==0o600,"LEDGER_MODE")
        return json.loads(raw)
    finally:os.close(d)
def command(*args):
    return subprocess.run(args,check=True,capture_output=True,text=True,timeout=20,env={"PATH":"/usr/bin:/bin","LC_ALL":"C"}).stdout.strip()
def pids():
    return tuple(command("/usr/bin/systemctl","show",s,"-p","MainPID","--value") for s in ("native-bootstrap.service","console-mcp.service","repo-mcp.service"))
def idle_sockets(count):
    for s in SOCKETS:
        need(command("/usr/bin/systemctl","is-active",s)=="active" and command("/usr/bin/systemctl","show",s,"-p","NConnections","--value")=="0" and command("/usr/bin/systemctl","show",s,"-p","NAccepted","--value")==str(count),"SOCKET_BUSY_OR_CHANGED")
def no_roles():
    need(not command("/usr/bin/systemctl","list-units","--type=service","--state=active,activating,deactivating","--no-legend","--plain","aeqh-e28-gpu-*.service"),"ACTIVE_ROLE")
def fsync_root():
    d=os.open(ROOT,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW);os.fsync(d);os.close(d)
def replace(name,data,meta):
    fd,path=tempfile.mkstemp(prefix=".owner-e29-",dir=ROOT)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(data);os.fchown(f.fileno(),meta[0],meta[1]);os.fchmod(f.fileno(),meta[2]);f.flush();os.fsync(f.fileno())
        os.replace(path,ROOT/name);fsync_root()
    finally:
        if os.path.exists(path):os.unlink(path)
def main():
    need(os.getuid()==os.geteuid()==0 and sys.argv[1:]==["--activate-two-pair-pilot"],"OWNER_REQUIRED")
    need(pathlib.Path("/proc/sys/kernel/random/boot_id").read_text().strip()==BOOT,"BOOT_CHANGED")
    r=directory(ROOT,0)
    try:
        old={k:read(r,k,0,h) for k,h in OLD.items()}
        stable={k:read(r,k,0,h) for k,h in STABLE.items()}
        for name in ADDITIONS:need(not os.path.lexists(ROOT/name),"ADDITION_ALREADY_EXISTS:"+name)
    finally:os.close(r)
    d=directory(SRC,1000)
    try:
        new={k:read(d,k,1000,h)[0] for k,h in NEW.items()}
        rows=json.loads(read(d,"cases.json",1000,CASE_SHA)[0])
    finally:os.close(d)
    prior=json.loads(old["grant.json"][0])
    need(prior["campaign"]==HISTORY[-1][0] and prior["boot"]==BOOT and len(prior["cases"])==42,"PRIOR_GRANT")
    reg={v["id"]:v for v in json.loads(stable["e28-matrix-v1.json"][0])["cases"]}
    confirmed=set()
    for campaign,count in HISTORY:
        state=pathlib.Path("/var/lib/aeqh-e28-coordinator")/campaign
        for i in range(count):
            begin=json_state(state/f"{i}.begin");terminal=json_state(state/f"{i}.terminal");receipt=json_state(state/f"case-{i}"/"receipt.json")
            key=(begin["fixture"],begin["repeat"]);v=reg[key[0]];raw=bytes.fromhex(receipt["output_i64le"])
            need(key not in confirmed and terminal=={"nonce":begin["nonce"],"status":"VERIFIED_PASS"} and receipt["nonce"]==begin["nonce"] and (receipt["fixture"],receipt["repeat"])==key and receipt["status"]=="GPU_STAGE2_CASE_PASS_NOT_FULL_QUALIFICATION" and receipt["live_authorized"] is True and len(raw)==8*v["output_elements"] and digest(raw)==receipt["output_sha256"]==v["y_sha256"],"PRIOR_LEDGER")
            confirmed.add(key)
    need(len(confirmed)==48 and confirmed=={(k,i) for k in reg for i in (1,2,3)},"PRIOR_COMPLETE")
    expected=[dict(fixture=k,repeat=1,output_sha256=reg[k]["y_sha256"]) for k in ("s3-ternary-1024x1024-b1","s3-pentary-1024x1024-b1")]
    need(rows==expected and all(reg[v["fixture"]]["shape"]==[1,1024,1024] for v in rows),"PILOT_SCOPE")
    need(old["stage2-worker"][1]==(0,981,0o550) and old["stage2-supervisor"][1]==(0,983,0o550),"ELF_MODE")
    idle_sockets(42);no_roles()
    before=pids();need(all(p.isdigit() and int(p)>1 for p in before),"RUNTIME_HEALTH")
    ck=pathlib.Path(tempfile.mkdtemp(prefix="e29-pilot-switch-",dir="/root"))
    for name,(data,meta) in old.items():
        f=ck/name;f.write_bytes(data);f.chmod(0o400)
    (ck/"metadata.json").write_text(json.dumps({k:[*v[1],OLD[k]] for k,v in old.items()},sort_keys=True))
    print("CHECKPOINT",ck,flush=True)
    installed=[]
    try:
        command("/usr/bin/systemctl","stop",*SOCKETS);no_roles()
        now=int(time.time())
        grant=dict(version=2,scope="e29-pair-pilot",campaign=uuid.uuid4().hex,boot=BOOT,not_before=now-1,not_after=now+1799,matrix_sha256=STABLE["e28-matrix-v1.json"],worker_sha256=NEW["stage2-worker"],supervisor_sha256=NEW["stage2-supervisor"],cases=rows)
        new["grant.json"]=(json.dumps(grant,sort_keys=True,separators=(",",":"))+"\n").encode()
        for name,data in new.items():
            replace(name,data,old[name][1] if name in old else (0,0,0o444));installed.append(name)
        r=directory(ROOT,0)
        try:
            for name,data in new.items():read(r,name,0,digest(data))
            for name,h in STABLE.items():read(r,name,0,h)
        finally:os.close(r)
        command("/usr/bin/systemctl","start",SOCKETS[1],SOCKETS[2],SOCKETS[0])
        idle_sockets(0);no_roles();need(pids()==before,"PRODUCTION_CHANGED")
    except BaseException:
        command("/usr/bin/systemctl","stop",*SOCKETS)
        no_roles()
        for name,(data,meta) in old.items():replace(name,data,meta)
        for name in ADDITIONS:
            path=ROOT/name
            if os.path.lexists(path):
                r=directory(ROOT,0)
                try:read(r,name,0,NEW[name])
                finally:os.close(r)
                path.unlink();fsync_root()
        command("/usr/bin/systemctl","start",SOCKETS[1],SOCKETS[2],SOCKETS[0])
        idle_sockets(0)
        print("E29_PILOT_ROLLED_BACK",ck,flush=True)
        raise
    print("E29_PILOT_GRANT_ACTIVE_NO_COMPUTE",grant["campaign"],grant["not_after"],flush=True)
if __name__=="__main__":main()
