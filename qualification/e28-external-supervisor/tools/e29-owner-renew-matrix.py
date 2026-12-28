#!/usr/bin/python3
"""One bounded E29 grant renewal; exact current profile, no code/runtime change."""
import hashlib,json,os,pathlib,stat,subprocess,sys,tempfile,time,uuid
ROOT=pathlib.Path("/opt/aeqh-native/e28-gpu-capsule")
SRC=pathlib.Path("/home/alex/smartresponse/e29-pilot-activation.pZ90as")
BOOT="f6043cc4-c37a-4120-9510-5726b556900d"
PILOT="80879f3de6564b5695e5531686f0aee6"
OLD_GRANT="c669dbba8df9be1158b1937211eba2b06e0fab3c6e2fa65b91f3e25b1335345b"
CASE_SHA="6358383c10ffa6495dd7c2d43b754a7706cef907bddd289d6c17fe7b815eb428"
PROFILE={
"admission.py":"8c1768a27a45a36ac9080cfd87b62c6884cbe22d204fa8c899ef5c2ed5df2b39",
"worker-contract.py":"8ea25e673c7e46f9042cb243d48d0e2e17aa6bf68424474c45cd532a0d4f6a9c",
"stage2-worker-role.py":"4929f38311d809632ad430f63bb30dc094c6c57635c16f203f3bf7165a580c07",
"stage2-coordinator.py":"bd9bb4a5d47d1b153040a17b144b2e1abbd3a60694aa12e4e85455ad5a44cbe3",
"e29-private-worker-relay.py":"c7ec1819876cbd826e2f3ac3530c5462948adfbced0d7f62a293602fd2ca0849",
"e29-pair-wire.py":"7fe77c688ea4313ea7b3e94654381fe1c0aa6f695b1ee1aa62f09f3f45f4390e",
"e29-timing-contract.py":"a4d7b4b5bcabb4e27c0922d53deec980335521394a69cb195ce3cb867b1dd4b2",
"stage2-worker":"9f6b3a856815a5ae3f1b4230cdbd3112831ac32e9c58c9f6e0d038e7e7974b1d",
"stage2-supervisor":"03720353f865586474788f2fb65470db44b9221212e929bf8be3a779773b77d3",
"e28-matrix-v1.json":"e0de07f36eb16543e3f4f43b9ca34ff8610c764e99778f376c0e5b269573433a",
"roles.py":"5d39a0e6b9ca8ce833a25e8f02197e9270605992b6a93035a677e22e17a279f2",
"sensor-contract.py":"15423926fe3af57eb2acd6dd8f11c5be44dfa706d07b714f9f5fb03adf151012",
"stage0-preflight.py":"d405ddd35c7342c804ff81d6a8c12b15aa17f1a5924f4ff9ee6e467a29b61e3c",
"stage2-sensor-role.py":"9de1f9ddb3bcb56c1cbfbc8812a13fd9202bc6e66214357a2ffb482d9f4b06ce",
"stage2-private-worker-relay.py":"86f31299d4d247d1e1cc54ae74582d3ae30da79cd59e3491959a16a73d92596f",
}
SOCKETS=tuple("aeqh-e28-gpu-"+r+".socket" for r in ("coordinator","sensor","worker"))
def need(ok,why):
    if not ok:raise RuntimeError(why)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def read(path,uid,pin=None,cap=16_000_000):
    need(path.resolve()==path,"FILE_PATH:"+str(path))
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno());need(stat.S_ISREG(st.st_mode) and st.st_uid==uid and stat.S_IMODE(st.st_mode)&0o022==0 and st.st_nlink==1 and 0<st.st_size<=cap,"FILE_CUSTODY:"+str(path))
        raw=f.read(cap+1);end=os.fstat(f.fileno())
        need(len(raw)==st.st_size and (st.st_dev,st.st_ino,st.st_size,st.st_ctime_ns)==(end.st_dev,end.st_ino,end.st_size,end.st_ctime_ns) and (pin is None or sha(raw)==pin),"FILE_PIN:"+str(path))
        return raw
def command(*args):
    return subprocess.run(args,check=True,capture_output=True,text=True,timeout=20,env={"PATH":"/usr/bin:/bin","LC_ALL":"C"}).stdout.strip()
def pids():
    return tuple(command("/usr/bin/systemctl","show",s,"-p","MainPID","--value") for s in ("native-bootstrap.service","console-mcp.service","repo-mcp.service"))
def idle(count):
    for s in SOCKETS:
        need(command("/usr/bin/systemctl","is-active",s)=="active" and command("/usr/bin/systemctl","show",s,"-p","NConnections","--value")=="0" and command("/usr/bin/systemctl","show",s,"-p","NAccepted","--value")==str(count),"SOCKET_BUSY_OR_CHANGED")
def no_roles():
    need(not command("/usr/bin/systemctl","list-units","--type=service","--state=active,activating,deactivating","--no-legend","--plain","aeqh-e28-gpu-*.service"),"ACTIVE_ROLE")
def replace(raw):
    fd,tmp=tempfile.mkstemp(prefix=".e29-grant-",dir=ROOT)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(raw);os.fchown(f.fileno(),0,0);os.fchmod(f.fileno(),0o444);f.flush();os.fsync(f.fileno())
        os.replace(tmp,ROOT/"grant.json")
        d=os.open(ROOT,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW);os.fsync(d);os.close(d)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def main():
    need(os.getuid()==os.geteuid()==0 and sys.argv[1:]==["--renew-e29-matrix46"],"OWNER_REQUIRED")
    need(pathlib.Path("/proc/sys/kernel/random/boot_id").read_text().strip()==BOOT,"BOOT_CHANGED")
    old_raw=read(ROOT/"grant.json",0,OLD_GRANT,16384);old=json.loads(old_raw)
    need(old["version"]==2 and old["scope"]=="e29-pair-pilot" and old["campaign"]==PILOT and old["boot"]==BOOT and len(old["cases"])==2,"OLD_GRANT")
    pins={key:read(ROOT/key,0,pin) for key,pin in PROFILE.items()}
    reg={x["id"]:x for x in json.loads(pins["e28-matrix-v1.json"])["cases"]};need(len(reg)==16,"MATRIX")
    rows=json.loads(read(SRC/"batch-cases.json",1000,CASE_SHA,16384))
    verified=set()
    state=pathlib.Path("/var/lib/aeqh-e28-coordinator")/PILOT
    for i,row in enumerate(old["cases"]):
        begin=json.loads(read(state/f"{i}.begin",989,cap=4096));terminal=json.loads(read(state/f"{i}.terminal",989,cap=4096))
        folder=state/f"case-{i}";r=json.loads(read(folder/"receipt.json",989,cap=1_000_000))
        nr_raw=read(folder/"numeric-receipt.json",989,cap=4096);nr=json.loads(nr_raw)
        timing_raw=read(folder/"pair-timing.json",989,cap=4096);pair=json.loads(timing_raw)
        wire=read(folder/"pair-wire.raw",989,cap=1_000_000);case=reg[row["fixture"]]
        outputs=[read(folder/f"actual-{mode}.i64le",989,cap=8*case["output_elements"]) for mode in ("cold","warm")]
        need(begin=={"fixture":row["fixture"],"repeat":row["repeat"],"nonce":r["nonce"]} and terminal=={"nonce":r["nonce"],"status":"VERIFIED_PASS"} and r["status"]=="GPU_E29_PAIR_PASS_NOT_FULL_QUALIFICATION" and r["live_authorized"] is True and r["fixture"]==row["fixture"] and r["repeat"]==row["repeat"],"PILOT_LEDGER")
        need(all(len(x)==8*case["output_elements"] and sha(x)==case["y_sha256"]==row["output_sha256"] for x in outputs) and r["output_i64le"]==[x.hex() for x in outputs] and r["output_sha256"]==[case["y_sha256"]]*2,"PILOT_OUTPUT")
        need(nr["status"]=="GPU_E29_PAIR_VERIFIED" and nr["nonce"]==r["nonce"] and nr["exit"]==0 and nr["guards"]==2 and nr["cleanup"] in ("empty","removed") and r["worker_cleanup"] in ("empty","removed") and r["sensor_cleanup"] in ("empty","removed") and sha(nr_raw)==r["numeric_receipt_sha256"] and sha(timing_raw)==nr["timing_sha256"]==r["pair_timing_sha256"] and sha(wire)==nr["wire_sha256"]==r["pair_wire_sha256"],"PILOT_CUSTODY")
        need(pair==r["pair"] and pair["campaign_nonce"]==r["nonce"] and pair["worker_sha256"]==PROFILE["stage2-worker"] and pair["supervisor_sha256"]==PROFILE["stage2-supervisor"] and pair["final_live_bytes"]==0 and pair["release_count"]==1 and [x["launches"] for x in pair["steps"]]==[1,2] and [x["guard_checks"] for x in pair["steps"]]==[1,2] and all(x["weight_uploads"]==1 for x in pair["steps"]),"PILOT_PAIR")
        verified.add((row["fixture"],row["repeat"]))
    need(len(rows)==46 and len(verified)==2 and len({(r["fixture"],r["repeat"]) for r in rows})==46 and not verified&{(r["fixture"],r["repeat"]) for r in rows} and verified|{(r["fixture"],r["repeat"]) for r in rows}=={(k,i) for k in reg for i in (1,2,3)} and all(r["output_sha256"]==reg[r["fixture"]]["y_sha256"] for r in rows),"MATRIX_SCOPE")
    idle(2);no_roles();before=pids();need(all(v.isdigit() and int(v)>1 for v in before),"RUNTIME_HEALTH")
    checkpoint=pathlib.Path(tempfile.mkdtemp(prefix="e29-matrix46-renew-",dir="/root"))
    f=checkpoint/"grant.json";f.write_bytes(old_raw);f.chmod(0o400)
    print("CHECKPOINT",checkpoint,flush=True)
    try:
        command("/usr/bin/systemctl","stop",*SOCKETS);no_roles()
        # The grant is the only installed file changed; all code and units remain pinned.
        need(read(ROOT/"grant.json",0,OLD_GRANT)==old_raw,"GRANT_DRIFT")
        now=int(time.time());new=dict(old,campaign=uuid.uuid4().hex,scope="e29-pair-batch",not_before=now-1,not_after=now+1799,cases=rows)
        raw=(json.dumps(new,sort_keys=True,separators=(",",":"))+"\n").encode();replace(raw)
        need(read(ROOT/"grant.json",0,sha(raw))==raw,"NEW_GRANT")
        for name,pin in PROFILE.items():read(ROOT/name,0,pin)
        command("/usr/bin/systemctl","start",SOCKETS[1],SOCKETS[2],SOCKETS[0]);idle(0);no_roles();need(pids()==before,"PRODUCTION_CHANGED")
    except BaseException:
        command("/usr/bin/systemctl","stop",*SOCKETS);no_roles();replace(old_raw)
        command("/usr/bin/systemctl","start",SOCKETS[1],SOCKETS[2],SOCKETS[0]);idle(0)
        print("E29_MATRIX_GRANT_ROLLED_BACK",checkpoint,flush=True);raise
    print("E29_MATRIX46_GRANT_ACTIVE_NO_COMPUTE",new["campaign"],new["not_after"],flush=True)
if __name__=="__main__":main()
