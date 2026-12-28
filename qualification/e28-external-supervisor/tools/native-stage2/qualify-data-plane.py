#!/usr/bin/python3
import datetime as dt,hashlib,json,os,pathlib,runpy,select,socket,subprocess,tempfile,threading,time,types
ROOT=pathlib.Path(__file__).resolve().parent
M=runpy.run_path(str(ROOT/"stage2-coordinator.py"));G=M["execute"].__globals__;R=G["R"];P=G["P"];W=G["W"];A=G["A"]
reg=W["registry"]();e=reg["s2-ternary-b1"];q={"op":"run-case","campaign":"a"*32,"fixture":e["id"],"repeat":1,"nonce":"b"*32};m={"campaign":q["campaign"],"cases":[{"fixture":e["id"],"repeat":1,"output_sha256":e["y_sha256"]}]};baseline={"temperature_c":50,"power_limit_w":45,"vram_used_mib":6,"utilization_pct":0}
member={"pid":123,"uid":988,"start_ticks":1,"cgroup":"/synthetic"};wit={"member":member,"role":"sensor","invocation":"1"*32}
threads=[];errors=[]
def connect(q,d,fail=False):
    a,b=socket.socketpair()
    def sensor():
        raw=bytearray()
        with b:
            try:
                assert R["recv"](b,d)=={"op":"start","nonce":q["nonce"]}
                R["send"](b,{"status":"SENSOR_STARTED","nonce":q["nonce"],"child":member},d)
                while True:
                    ready,_,_=select.select([b],[],[],.09)
                    if ready:
                        assert R["recv"](b,d)=={"op":"stop","nonce":q["nonce"]};break
                    t=dt.datetime.now(dt.timezone.utc).strftime("%Y/%m/%d %H:%M:%S.%f")
                    line=(", ".join([t,"00000000:01:00.0","7.5","75" if fail else "51","12","6","0",*["Not Active"]*5])+"\n").encode()
                    raw.extend(line);R["send"](b,{"status":"SENSOR_SAMPLE","nonce":q["nonce"],"raw_hex":line.hex()},d)
                R["send"](b,{"status":"SENSOR_TERMINAL_PENDING_OUTER_CLEANUP","nonce":q["nonce"],"witness":wit,"child":member,"baseline":baseline,"final":baseline,"raw_sha256":hashlib.sha256(raw).hexdigest(),"complete_frames":raw.count(b"\n"),"partial_tail":""},d)
            except (ValueError,OSError,TimeoutError,RuntimeError) as x:errors.append(str(x))
    t=threading.Thread(target=sensor);threads.append(t);t.start()
    return a,wit,pathlib.Path("/nonexistent"),{"baseline":baseline}
# Test-only injection; no installed code, device or systemd role touched.
fault=[None]
G["sensor_connect"]=lambda q,d:connect(q,d,fault[0]=="sensor")
G["check_ac"]=lambda:None
P["proc"]=lambda pid:member if pid==123 and not completed[0] else None
P["uid"]=lambda role:os.getuid()
P["clean"]=lambda *_:(completed.__setitem__(0,True) or "removed")
W["sealed_elf"]=lambda *a,**k:os.open("/dev/null",os.O_RDONLY)
real_popen=subprocess.Popen
def popen(args,**kw):
    kw["env"]["E28_FAKE_FAULT"]=fault[0] or "none"
    return real_popen(["/usr/bin/python3","-I","-B",str(ROOT/"fake-supervisor.py")],**kw)
G["subprocess"]=types.SimpleNamespace(Popen=popen,TimeoutExpired=subprocess.TimeoutExpired,STDOUT=subprocess.STDOUT,DEVNULL=subprocess.DEVNULL)
os.environ["INVOCATION_ID"]="1"*32
completed=[False]
with tempfile.TemporaryDirectory() as t:
    out=pathlib.Path(t);proof,result=G["execute"](q,m,out,offline_rehearsal=True)
    assert proof is None and result["status"]=="SYNTHETIC_DATA_PLANE_REHEARSAL_ONLY" and result["live_authorized"] is False
    assert (out/"sensor.raw").stat().st_size>0
for mode in ("sensor","bad-output"):
    completed[0]=False;fault[0]=mode
    with tempfile.TemporaryDirectory() as t:
        out=pathlib.Path(t)
        try:G["execute"](q,m,out,offline_rehearsal=True)
        except (RuntimeError,ValueError,OSError,TimeoutError):pass
        else:raise AssertionError("BAD_CASE_ACCEPTED")
        assert not (out/"receipt.json").exists()
for t in threads:t.join(3);assert not t.is_alive()
print("E28_SYNTHETIC_DATA_PLANE_REHEARSAL_PASS_NO_GPU")

