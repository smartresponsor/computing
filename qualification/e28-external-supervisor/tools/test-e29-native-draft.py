"""CPU-only qualification of generated held native admission and protected wire custody."""
import copy
import hashlib
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

root, data, worker, supervisor=map(Path,sys.argv[1:])
W=runpy.run_path(str(root/"worker-contract.py"))
R=runpy.run_path(str(root/"stage2-worker-role.py"))
C=runpy.run_path(str(root/"stage2-coordinator.py"))
A=W["A"];reg=W["registry"]()
assert not R["LIVE_ROLE_PROFILE_ENABLED"] and not C["LIVE_COORDINATOR_PROFILE_ENABLED"]
assert len(reg)==16
assert hashlib.sha256(worker.read_bytes()).hexdigest()==W["WORKER_SHA"]
assert hashlib.sha256(supervisor.read_bytes()).hexdigest()==R["SUPERVISOR_SHA"]
def refuse(fn):
    try:fn()
    except (ValueError,PermissionError,OSError):return
    raise AssertionError("unexpected acceptance")
boot="a"*32; now=1000
def grant(case):
    return dict(version=2,campaign="b"*32,boot=boot,not_before=999,not_after=1100,matrix_sha256=W["MATRIX_SHA"],
                worker_sha256=W["WORKER_SHA"],supervisor_sha256=R["SUPERVISOR_SHA"],
                cases=[dict(fixture=case["id"],repeat=1,output_sha256=case["y_sha256"])],scope="e29-pair-pilot")
def parse(m):
    return A["parse"](A["encode"](m),reg,boot,now,W["WORKER_SHA"],R["SUPERVISOR_SHA"])
def wire_fixture(e,job):
    b,m,k=e["shape"];g=5 if e["alphabet"]=="ternary" else 3
    weights=m*((k+g-1)//g);x=b*k;guard=b*m*8+64
    raw=(data/(e["id"].rsplit("-b",1)[0]+".y.i64le")).read_bytes()[:b*m*8]
    fields=job.decode().strip().split()
    head=("PAIR1 "+" ".join(fields[1:10])+" 100 100 100 100 3000 0 1\n").encode()
    lines=[head]
    for i,mode in enumerate(("cold","warm")):
        lines.append((" ".join(map(str,["STEP1",mode,i+1,1000,e["y_sha256"],i+1,i+1,1,3-i,2,x+guard+(weights if i==0 else 0),guard,weights,100,100,100,100,100]))+"\n").encode())
        lines.append(f"DATA1 {mode} {b*m} {raw.hex()}\n".encode())
    return b"".join(lines),raw
for e in reg.values():
    m=parse(grant(e))
    q=dict(op="worker-bind",campaign=m["campaign"],fixture=e["id"],repeat=1,nonce="c"*32)
    job,c,full=W["bind"](q,m,reg)
    assert c==e and full and len(job)<=512
    raw,expected=wire_fixture(e,job)
    pair,outputs=W["exact_wire"](raw,job,c,full)
    assert outputs==[expected,expected]
    supervisor_wire=W["supervisor_wire"](c,outputs)
    assert supervisor_wire.endswith(b"GUARDS 2\n") and supervisor_wire.count(b"DATA i64le ")==2
    assert C["public_request"](dict(q,op="run-case"),m)["fixture"]==e["id"]
    refuse(lambda:W["exact_wire"](raw[:-1],job,c,full))
    refuse(lambda:W["bind"](dict(q,repeat=2),m,reg))
    refuse(lambda:W["bind"](dict(q,nonce="0"*32),m,reg))
e=next(iter(reg.values()));m=grant(e)
for key,value in [("version",1),("scope","e28-stage2-pilot"),("worker_sha256","0"*64),("supervisor_sha256","0"*64),("boot","x"),("not_after",999),("not_after",4000)]:
    bad=copy.deepcopy(m);bad[key]=value;refuse(lambda:parse(bad))
bad=copy.deepcopy(m);bad["cases"].append(bad["cases"][0]);refuse(lambda:parse(bad))
bad=copy.deepcopy(m);bad["cases"][0]["output_sha256"]="9"*64;refuse(lambda:parse(bad))
with tempfile.TemporaryDirectory() as tmp:
    path=Path(tmp);q=dict(op="worker-bind",campaign=m["campaign"],fixture=e["id"],repeat=1,nonce="c"*32)
    ledger=A["Campaign"](path,parse(m))
    i=ledger.begin(e["id"],1,q["nonce"],now)
    refuse(lambda:ledger.begin(e["id"],1,q["nonce"],now))
    proof=dict(numeric_exact=True,guards=True,worker_zero=True,worker_cleanup=True,sensor_cleanup=True,journal_continuity=True,idle_return=True)
    refuse(lambda:ledger.verified_pass(i,q["nonce"],proof))
    ledger.verified_pass(i,q["nonce"],dict(proof,timing_pair=True))
    refuse(lambda:ledger.begin(e["id"],1,"d"*32,now))
    ledger.close()
    f=path/"raw";A["exclusive"](f,b"exact")
    assert W["protected_read"](f,5)==b"exact"
    refuse(lambda:W["protected_read"](f,4))
    refuse(lambda:A["exclusive"](f,b"duplicate"))
    link=path/"link";link.symlink_to(f);refuse(lambda:W["protected_read"](link,5))
    f.chmod(0o644);refuse(lambda:W["protected_read"](f,5))
for file,args,expect in [
    ("stage2-worker-role.py",["--serve"],"LIVE_WORKER_ROLE_DISABLED"),
    ("stage2-coordinator.py",["--serve"],"LIVE_COORDINATOR_PROFILE_DISABLED"),
    ("stage2-sensor-role.py",["--serve"],"LIVE_SENSOR_ROLE_DISABLED"),
    ("e29-private-worker-relay.py",["--pair-relay"],"E29_RELAY_HELD_OR_MODE"),
]:
    r=subprocess.run(["/usr/bin/python3","-I","-B",str(root/file),*args],stdin=subprocess.DEVNULL,capture_output=True,timeout=5)
    assert r.returncode!=0 and not r.stdout and expect.encode() in r.stderr,(file,r.stderr)
print("E29_NATIVE_DRAFT_ADMISSION_WIRE_CUSTODY_HOLD_PASS_NO_GPU",len(reg))
