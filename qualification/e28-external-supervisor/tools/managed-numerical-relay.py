#!/usr/bin/env python3
"""Trusted owner-only managed CPU numerical fixture; cannot launch CUDA."""
import argparse
import hashlib
import json
import struct as binary
import os
from pathlib import Path
import re
import runpy
import socket
import struct
import sys
import tempfile
import time
import uuid

SELF = Path(__file__).resolve()
HARNESS = SELF.with_name("qualify-contained-ipc.py")
HARNESS_HASH = "6ccf8a8f61dccdf7f08f5a9addd4404a5244db1e3bdeb69ed4c9042fcaa04979"
def guarded_scalar(job,full=False):
    # Pure fixture generator only. Never call a CUDA relay or load a driver.
    g=runpy.run_path(str(SELF.with_name("stage1-managed-relay.py")),run_name="cpu_only_scalar")
    return g["guarded_scalar"](job,full)

def scalar(job):
    fields=job.decode("ascii").strip().split(" ")
    need(len(fields)==6 and fields[0]=="JOB" and fields[3]=="00000000:01:00.0" and fields[5]=="1","NUMERIC_BINDING")
    fixtures={
        "e28-ternary-first":([1,-1,0,1,-1,-1,1,0],[10,-20,30,127]),
        "e28-pentary-extreme":([-2,2,2,-2],[-128,127,-1,1]),
    }
    need(fields[2] in fixtures,"UNKNOWN_FIXTURE")
    w,a=fixtures[fields[2]]
    result=[sum(x*y for x,y in zip(w[i:i+len(a)],a)) for i in range(0,len(w),len(a))]
    digest=hashlib.sha256(binary.pack("<"+"q"*len(result),*result)).hexdigest()
    need(digest==fields[4],"EXPECTED_HASH_MISMATCH")
    return result

def worker(address,guarded=False,full=False):
    guarded=guarded or full
    need(os.getuid()==os.geteuid()==1000,"OWNER_REQUIRED")
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as peer:
        peer.connect(address)
        f=peer.makefile("rb")
        job=f.readline(513)
        values=guarded_scalar(job,full) if guarded else scalar(job)
        peer.sendall(b"READY\n")
        need(f.readline(16)==b"GO\n","GRANT_INVALID")
        # CPU-only independent scalar fixture; no CUDA import or executable.
        raw=runpy.run_path(str(SELF.with_name("stage1-managed-relay.py")),run_name="cpu_full_frame")["full_frame"](values) if full else ("VALUES "+" ".join(map(str,values))+"\n").encode("ascii")
        peer.sendall(b"RESULT "+job[4:-1]+b" PASS 0 0\n"+raw+(b"GUARDS 1\n" if guarded else b""))
        f.close()


def need(ok, why):
    if not ok:
        raise RuntimeError(why)

def outer_frame():
    data = sys.stdin.buffer.readline(513)
    need(0 < len(data) <= 512 and data.endswith(b"\n"), "OUTER_FRAME_INVALID")
    return data

def emit(data):
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()

def main(guarded=False,full=False):
    guarded=guarded or full
    g=runpy.run_path(str(SELF.with_name("stage1-managed-relay.py")),run_name="cpu_full_transport") if full else None
    need(os.getuid() == os.geteuid() == 1000, "OWNER_REQUIRED")
    os.umask(0o077)
    need(hashlib.sha256(HARNESS.read_bytes()).hexdigest() == HARNESS_HASH,
         "HARNESS_HASH_MISMATCH")
    h = runpy.run_path(str(HARNESS), run_name="managed_fixture_helpers")
    tree = h["tree_helpers"]()
    need(h["command"](["/usr/bin/stat","-fc","%T","/sys/fs/cgroup"]).stdout.strip()=="cgroup2fs",
         "CGROUP_V2_REQUIRED")
    job = outer_frame()
    need(re.fullmatch(rb"JOB [A-Za-z0-9:._-]{1,80} [A-Za-z0-9:._-]{1,80} [A-Za-z0-9:._-]{1,80} [0-9a-f]{64} [1-9][0-9]{0,9}\n",job),
         "JOB_BINDING_INVALID")
    values=guarded_scalar(job,full) if guarded else scalar(job)
    expected=b"RESULT "+job[4:-1]+b" PASS 0 0\n"+(g["full_frame"](values) if full else ("VALUES "+" ".join(map(str,values))+"\n").encode("ascii"))
    if guarded:expected+=b"GUARDS 1\n"
    receipt_path=Path(os.environ["E28_NUMERIC_RECEIPT"])
    need(receipt_path.is_absolute() and receipt_path.parent.is_dir() and not receipt_path.exists(),"NUMERIC_RECEIPT_CUSTODY")
    unit="e28-ipc-"+uuid.uuid4().hex+".service"
    show=h["show"]
    cmd=h["command"]
    need(show(unit).get("LoadState")=="not-found","UNIT_COLLISION")
    inv=None
    witness=None
    deadline=time.monotonic()+13
    with tempfile.TemporaryDirectory(prefix="e28-relay-") as directory:
        address=str(Path(directory)/"peer.sock")
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as listener:
            listener.bind(address)
            listener.listen(1)
            listener.settimeout(4)
            try:
                cmd([h["RUN"],"--user","--quiet",f"--unit={unit}","--service-type=exec",
                     "--property=KillMode=control-group","--property=SendSIGKILL=yes",
                     "--property=Delegate=no","--property=Restart=no",
                     "--property=RuntimeMaxSec=8s","--property=TimeoutStopSec=1s",
                     "--property=TasksMax=8","--property=NoNewPrivileges=yes",
                     "--property=RemainAfterExit=yes","--property=StandardOutput=null",
                     "--property=StandardError=null","--",h["PYTHON"],"-I","-B",str(SELF),
                     "--full-worker" if full else "--guarded-worker" if guarded else "--worker",address])
                initial=show(unit)
                h["verify_context"](unit,initial)
                inv=initial["InvocationID"]
                peer,_=listener.accept()
                with peer:
                    pid,uid,_=struct.unpack("3i",peer.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                    need(uid==os.getuid() and pid==int(initial["MainPID"]),"PEER_PID_MISMATCH")
                    group=tree["cgroup_path"](unit,initial["ControlGroup"])
                    st=group.stat()
                    inode=(st.st_dev,st.st_ino)
                    member=tree["proc"](pid)
                    need(member and member["uid"]==uid and member["cgroup"]==initial["ControlGroup"],
                         "PEER_CGROUP_MISMATCH")
                    members=[member]
                    need(tree["populated"]((group/"cgroup.events").read_text()),"CGROUP_NOT_POPULATED")
                    need(show(unit).get("InvocationID")==inv,"INVOCATION_CHANGED")
                    h["send"](peer,job,deadline)
                    ready,closed=h["receive"](peer,deadline)
                    need(ready==b"READY\n" and not closed,"READY_INVALID")
                    # The outer policy must issue GO; no release from this relay.
                    emit(b"READY\n")
                    need(outer_frame()==b"GO\n","OUTER_GRANT_REFUSED")
                    # Reject inner unsolicited bytes or closure before forwarding GO.
                    peer.setblocking(False)
                    try:
                        extra=peer.recv(1)
                    except BlockingIOError:
                        extra=None
                    finally:
                        peer.setblocking(True)
                    need(extra is None,"PRE_GRANT_DATA_OR_EOF")
                    need(show(unit).get("InvocationID")==inv,"INVOCATION_CHANGED")
                    h["send"](peer,b"GO\n",deadline)
                    data,eof=g["receive_full"](peer,deadline,len(expected)) if full else h["receive"](peer,deadline,eof=True)
                    final=h["wait_terminal"](unit,inv,deadline)
                    valid=h["terminal_matches"](data,eof,expected,final,pid,inv)
                    need(show(unit).get("InvocationID")==inv,"STOP_INVOCATION_CHANGED")
                    cmd([h["CTL"],"--user","stop","--",unit])
                    cleanup=tree["observe_end"](group,inode,members,4)
                    need(valid and cleanup["all_exact_pids_gone"],"MANAGED_RESULT_OR_CLEANUP_REJECTED")
                    witness=f"CONTAINED {inv} {pid} {member['start_ticks']} {cleanup['cgroup_state']} ZERO\n".encode()
                    if full:
                        actual,raw=g["full_decode"](data)
                        need(actual==values,"FULL_CPU_VALUES")
                        with receipt_path.with_name("actual-output.i64le").open("xb") as f:f.write(raw)
                    else:
                        actual=[int(v) for v in data.decode("ascii").splitlines()[1].split(" ")[1:]]
                        raw=b""
                    receipt=dict(status="E28_CPU_NUMERICAL_RELAY_PASS",worker_kind="cpu_scalar_only",
                        gpu_invoked=False,go_forwarded=True,job=job.decode("ascii").rstrip(),
                        synthetic_guard=guarded,
                        actual_values=actual,full_output=full,output_bytes_sha256=hashlib.sha256(raw).hexdigest() if full else None,
                        wire=data.decode("ascii"),wire_sha256=hashlib.sha256(data).hexdigest(),
                        initial=initial,final=final,member=member,cleanup=cleanup,containment=witness.decode("ascii").rstrip())
                    with receipt_path.open("x") as f:json.dump(receipt,f,sort_keys=True,indent=2);f.write("\n")
            finally:
                if inv:
                    end=show(unit)
                    if end.get("InvocationID")==inv:
                        if end.get("ActiveState") in ("active","activating","deactivating"):
                            cmd([h["CTL"],"--user","stop","--",unit])
                        end=show(unit)
                        if end.get("InvocationID")==inv and end.get("ActiveState")=="failed":
                            cmd([h["CTL"],"--user","reset-failed","--",unit])
    need(witness is not None,"MANAGED_WITNESS_MISSING")
    emit(expected+witness)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    modes=parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--relay",action="store_true")
    modes.add_argument("--worker")
    modes.add_argument("--guarded-relay",action="store_true")
    modes.add_argument("--guarded-worker")
    modes.add_argument("--full-relay",action="store_true")
    modes.add_argument("--full-worker")
    args=parser.parse_args()
    try:
        if args.full_relay:main(full=True)
        elif args.full_worker:worker(args.full_worker,full=True)
        elif args.relay or args.guarded_relay:main(args.guarded_relay)
        elif args.guarded_worker:worker(args.guarded_worker,True)
        else:worker(args.worker)
    except Exception as exc:
        print(f"MANAGED_NUMERICAL_REFUSED:{exc}",file=sys.stderr)
        sys.exit(1)
