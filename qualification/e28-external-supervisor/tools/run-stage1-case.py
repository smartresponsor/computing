#!/usr/bin/env python3
"""Managed read-only sensor relay for the explicitly ignored Rust policy test."""
import hashlib
import datetime as dt
import json
import os
from pathlib import Path
import runpy
import select
import math
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import uuid

SELF=Path(__file__).resolve()
TREE_SHA="da3a9ff472811cd1bf6e1125d9e44f63235790649e66f2bd3c526d4a433a02d2"
SENSOR_SHA="0f0416e8823993f04d525e3e80a62686b2d12ead68b060a1dce37bd344a86448"

def need(ok,why):
    if not ok:raise RuntimeError(why)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def project_sample(line, baseline):
    fields=[v.strip() for v in line.decode("ascii").split(",")]
    need(len(fields)==12,"STAGE1_SENSOR_FIELD_COUNT")
    def num(v):
        need(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?",v),"SENSOR_NUMBER")
        n=float(v)
        need(math.isfinite(n),"SENSOR_NONFINITE")
        return n
    temp,power,used,util=map(num,fields[3:7])
    need(temp<75 and temp-baseline["temperature_c"]<10,"THERMAL_STOP")
    need(power<=baseline["power_limit_w"] and used<=baseline["vram_used_mib"]+1024 and 0<=util<=100,"RESOURCE_STOP")
    need(all(v=="Not Active" for v in fields[7:]),"THROTTLE_STOP")
    return (", ".join(fields[:4])+"\n").encode("ascii")

class RequestedSensor:
    """Validate every native frame; return only a newer fresh sample for an explicit request."""
    def __init__(self):
        self.latest=None
        self.last_timestamp=None
        self.last_arrival=None
        self.last_forward_timestamp=None
        self.received=0
        self.forwarded=0

    def ingest(self,line,baseline,now,wall):
        projected=project_sample(line,baseline)
        fields=projected.decode("ascii").strip().split(", ")
        need(fields[1]=="00000000:01:00.0" and fields[2]=="7.5","SENSOR_IDENTITY")
        ts=dt.datetime.strptime(fields[0],"%Y/%m/%d %H:%M:%S.%f").replace(tzinfo=dt.timezone.utc).timestamp()
        need(-.005<=wall-ts<=.200,"SENSOR_TIMESTAMP_STALE")
        if self.last_timestamp is not None:
            need(0<ts-self.last_timestamp<=.200 and now-self.last_arrival<=.200,"SENSOR_RAW_GAP")
        self.last_timestamp=ts
        self.last_arrival=now
        self.latest=(projected,ts)
        self.received+=1

    def take(self,now,wall):
        if self.latest is None:return None
        projected,ts=self.latest
        if ts==self.last_forward_timestamp:return None
        need(-.005<=wall-ts<=.200 and now-self.last_arrival<=.200,"SENSOR_FORWARD_STALE")
        self.last_forward_timestamp=ts
        self.forwarded+=1
        return projected

def validate_sensor_capture(sensor_wire,received,baseline):
    # Independently check raw custody without changing any stored byte.
    # A trailing partial frame is preserved but not counted as a sample.
    need(isinstance(sensor_wire,bytearray) and 0<len(sensor_wire)<65536,"SENSOR_CAPTURE_TYPE_OR_SIZE")
    frames=sensor_wire.split(b"\n")[:-1]
    need(len(frames)==received and received>0,"SENSOR_CAPTURE_COUNT_MISMATCH")
    previous=None
    for line in frames:
        projected=project_sample(line,baseline)
        fields=projected.decode("ascii").strip().split(", ")
        need(fields[1]=="00000000:01:00.0" and fields[2]=="7.5","SENSOR_CAPTURE_IDENTITY")
        timestamp=dt.datetime.strptime(fields[0],"%Y/%m/%d %H:%M:%S.%f")
        if previous is not None:need(0<(timestamp-previous).total_seconds()<=.200,"SENSOR_CAPTURE_GAP")
        previous=timestamp
    return len(frames)

def check_ac():
    need(any((q/"online").read_text().strip()=="1" for q in Path("/sys/class/power_supply").iterdir()
             if (q/"type").is_file() and (q/"type").read_text().strip()=="Mains"),"AC_LOST")

def qualify_stage1(rehearsal=False):
    session=os.environ.get("E28_STAGE1_RUN")
    full=session=="e28-gold-stage1-full-guarded-v1"
    guarded=full or session=="e28-gold-stage1-inline-guarded-v1"
    need(guarded or session=="e28-gold-stage1-20261227","OWNER_STAGE1_RUN_REQUIRED")
    need(os.getuid()==os.geteuid()==1000,"OWNER_REQUIRED")
    os.umask(0o077)
    root=Path(os.environ["E28_PERSISTENT_EVIDENCE"])
    need(root.is_absolute() and root.is_dir() and not list(root.iterdir()),"EVIDENCE_DIR")
    journal=root/"journal";journal.mkdir(mode=0o700)
    tree=SELF.with_name("qualify-process-tree.py")
    sensor=SELF.with_name("stage1-sensor.py")
    need(sha(tree)==TREE_SHA and sha(sensor)==SENSOR_SHA,"HELPER_HASH_MISMATCH")
    h=runpy.run_path(str(tree),run_name="e28_tree_helpers")
    unit="e28-persistent-"+uuid.uuid4().hex+".service"
    receipt=dict(schema=1,unit=unit,errors=[],live_authorized=not rehearsal,gpu_compute_launched=False,
                 production_mutation=False,cleanup_verified=False)
    invocation=None;group=None;inode=None;members=[];test=None
    sensor_wire=bytearray(); pending=bytearray(); paced=RequestedSensor()
    baseline=json.loads(Path(os.environ["E28_STAGE1_PREFLIGHT"]).read_bytes())["checks"]["gpu"]
    try:
        ps=h["cmd"](["/usr/bin/ps","-eo","pid,stat,comm"]).stdout.splitlines()
        need(not any(len(line.split())==3 and line.split()[-1]=="nvidia-smi" for line in ps[1:]),
             "EXISTING_NVIDIA_SMI_PROCESS")
        need(h["show"](unit).get("LoadState")=="not-found","UNIT_COLLISION")
        with tempfile.TemporaryDirectory(prefix="e28-policy-") as tmp:
            outer_addr=str(Path(tmp)/"rust.sock");inner_addr=str(Path(tmp)/"native.sock")
            with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as outer_listener,socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as inner_listener:
                outer_listener.bind(outer_addr);outer_listener.listen(1);outer_listener.settimeout(30)
                inner_listener.bind(inner_addr);inner_listener.listen(1);inner_listener.settimeout(3)
                env=os.environ.copy()
                env.update(E28_PERSISTENT_SENSOR_SOCKET=outer_addr,E28_PERSISTENT_JOURNAL_DIR=str(journal),
                           CUDA_VISIBLE_DEVICES="")
                env["E28_NUMERIC_RECEIPT"]=str(root/"numeric-receipt.json")
                env.pop("E28_STAGE1_REHEARSAL",None)
                if rehearsal:env["E28_STAGE1_REHEARSAL"]="cpu-only"
                case="owner_persistent_gpu_stage1"
                # The only Rust case is the exact ignored harmless worker policy. Compile before sensor start.
                test=subprocess.Popen([str(SELF.with_name("stage1-supervisor-test")),
                    "native_collector::tests::"+case,"--ignored","--exact","--nocapture"],
                    cwd=SELF.parent.parent,env=env,stdin=subprocess.DEVNULL)
                outer,_=outer_listener.accept()
                with outer:
                    rustpid,uid,_=struct.unpack("3i",outer.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                    need(uid==1000 and rustpid>1,"RUST_PEER_IDENTITY")
                    receipt["rust_peer_pid"]=rustpid
                    h["cmd"]([h["SYSTEMD_RUN"],"--user","--quiet",f"--unit={unit}","--service-type=exec",
                          "--property=KillMode=control-group","--property=SendSIGKILL=yes",
                          "--property=Delegate=no","--property=Restart=no",
                          "--property=RuntimeMaxSec=15s","--property=TimeoutStopSec=1s",
                          "--property=TasksMax=8","--property=NoNewPrivileges=yes",
                          "--property=StandardOutput=null","--property=StandardError=null",
                          "--",sys.executable,"-I","-B",str(sensor),"--fixture",inner_addr])
                    initial=h["show"](unit);invocation=initial.get("InvocationID")
                    h["fixed_contract"](initial,unit);receipt["initial"]=initial
                    inner,_=inner_listener.accept()
                    with inner:
                        pid,uid,_=struct.unpack("3i",inner.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                        need(uid==1000 and pid==int(initial["MainPID"]),"SENSOR_PEER_MISMATCH")
                        group=h["cgroup_path"](unit,initial["ControlGroup"])
                        st=group.stat();inode=(st.st_dev,st.st_ino)
                        member=h["proc"](pid)
                        need(member and member["uid"]==uid and member["cgroup"]==initial["ControlGroup"],
                             "SENSOR_PID_IDENTITY")
                        members=[member]
                        need(h["populated"]((group/"cgroup.events").read_text()),"SENSOR_CGROUP_EMPTY")
                        need(h["show"](unit).get("InvocationID")==invocation,"SENSOR_INVOCATION_CHANGED")
                        receipt.update(member=member,cgroup_inode=list(inode))
                        inner.settimeout(1);inner.sendall(b"START\n")
                        deadline=time.monotonic()+12
                        outer.settimeout(.2)
                        requested=False
                        while time.monotonic()<deadline:
                            ready,_,_=select.select([outer,inner],[],[],min(.005,max(0,deadline-time.monotonic())))
                            if outer in ready:
                                try:
                                    message=outer.recv(2)
                                    if not message:
                                        receipt["rust_close_kind"]="eof"
                                        break
                                    need(message==b"S" and not requested,"SENSOR_REQUEST_PROTOCOL")
                                    requested=True
                                except ConnectionResetError:
                                    # Deadline stop may leave unread samples in the socket.
                                    # Reset is not proof of successful Rust policy completion.
                                    receipt["rust_close_kind"]="reset"
                                    break
                            if inner in ready:
                                data=inner.recv(4096)
                                need(data,"SENSOR_EARLY_EOF")
                                need(len(sensor_wire)+len(data)<65536,"SENSOR_STREAM_CAP")
                                sensor_wire.extend(data)
                                pending.extend(data)
                                need(len(pending)<4096,"SENSOR_FRAME_LIMIT")
                                try:
                                    while b"\n" in pending:
                                        line,_,rest=pending.partition(b"\n");pending=bytearray(rest)
                                        check_ac()
                                        paced.ingest(line,baseline,time.monotonic(),time.time())
                                except (BrokenPipeError,ConnectionResetError):
                                    receipt["rust_close_kind"]="send_closed"
                                    break
                            try:
                                fresh=paced.take(time.monotonic(),time.time()) if requested else None
                                if fresh is not None:
                                    outer.sendall(fresh)
                                    requested=False
                            except (BrokenPipeError,ConnectionResetError):
                                receipt["rust_close_kind"]="send_closed"
                                break
                        receipt.update(sensor_frames_received=paced.received,sensor_frames_forwarded=paced.forwarded)
                        need(receipt.get("rust_close_kind"),"RELAY_DEADLINE")
        receipt["rust_exit"]=test.wait(timeout=5)
        need(receipt["rust_exit"]==0,"RUST_POLICY_FAILED")
        p=root/"numeric-receipt.json";n=json.loads(p.read_bytes())
        if full:
            g=runpy.run_path(str(SELF.with_name("stage1-managed-relay.py")),run_name="full_receipt_validation")
            fixture=os.environ["E28_STAGE1_FIXTURE"]
            need(n["job"].split(" ")[2]==fixture,"FULL_RECEIPT_FIXTURE")
            expected=g["guarded_scalar"]((n["job"]+"\n").encode("ascii"),True)
            actual,actual_output_bytes=g["full_decode"](n["wire"].encode("ascii"))
            need(n["full_output"] and actual==expected==n["actual_values"] and n["wire"].endswith("GUARDS 1\n")
                 and actual_output_bytes==(root/"actual-output.i64le").read_bytes() and hashlib.sha256(actual_output_bytes).hexdigest()==n["output_bytes_sha256"]
                 and n["go_forwarded"],"FULL_RECEIPT_INVALID")
            if rehearsal:
                need(n["status"]=="E28_CPU_NUMERICAL_RELAY_PASS" and n["worker_kind"]=="cpu_scalar_only"
                     and not n["gpu_invoked"] and n["synthetic_guard"] and not (root/"gpu-grant.json").exists(),"FULL_CPU_REHEARSAL_INVALID")
            else:
                need(n["status"]=="E28_GPU_STAGE1_RELAY_PASS" and n["worker_kind"]=="cuda_packed_sm75"
                     and n["gpu_invoked"] and n["guard_checks"]==1 and n["binary_sha256"]==g["FULL_ELF_HASH"]
                     and n["worker_commit"]==g["FULL_WORKER_COMMIT"],"FULL_GPU_RECEIPT_INVALID")
        elif rehearsal:
            expected=[-255,127,18,-13] if guarded else [157,40]
            need(n["status"]=="E28_CPU_NUMERICAL_RELAY_PASS" and n["worker_kind"]=="cpu_scalar_only" and not n["gpu_invoked"] and n["go_forwarded"] and n["actual_values"]==expected,"CPU_NUMERICAL_REHEARSAL_INVALID")
            if guarded:need(n["synthetic_guard"] and n["wire"].endswith("GUARDS 1\n") and not (root/"gpu-grant.json").exists(),"CPU_GUARD_REHEARSAL_INVALID")
        elif guarded:
            relay=SELF.with_name("stage1-managed-relay.py")
            g=runpy.run_path(str(relay),run_name="guarded_receipt_validation")
            fixture=os.environ["E28_STAGE1_FIXTURE"]
            need(n["job"].split(" ")[2]==fixture,"GUARDED_RECEIPT_FIXTURE")
            expected=g["guarded_scalar"]((n["job"]+"\n").encode("ascii"))
            need(n["status"]=="E28_GPU_STAGE1_RELAY_PASS" and n["worker_kind"]=="cuda_packed_sm75"
                 and n["binary_sha256"]==g["INLINE_ELF_HASH"] and n["worker_commit"]==g["INLINE_WORKER_COMMIT"]
                 and n["gpu_invoked"] and n["go_forwarded"] and n["guard_checks"]==1
                 and n["actual_values"]==expected and n["wire"].endswith("GUARDS 1\n"),"GUARDED_RECEIPT_INVALID")
        else:
            need(n["status"]=="E28_GPU_STAGE1_RELAY_PASS" and n["worker_kind"]=="cuda_packed_sm75"
                 and n["binary_sha256"]=="02d7446f53f296b03814e6e5921a3ddf5da429ff638c35860e2cc745a6e1c5e5"
                 and n["worker_commit"]=="e4a396612a735787d2c145458c9e56334c998fc3"
                 and n["gpu_invoked"] and n["go_forwarded"] and n["actual_values"]==([157,40] if os.environ["E28_STAGE1_FIXTURE"]=="e28-ternary-first" else [506])
                     ,"GPU_NUMERICAL_RECEIPT_INVALID")
        need(n["go_forwarded"]
             and n["cleanup"]["all_exact_pids_gone"] and n["cleanup"]["cgroup_state"] in ("empty","removed")
             and n["initial"]["InvocationID"]==n["final"]["InvocationID"]
             and int(n["initial"]["MainPID"])==n["member"]["pid"]==int(n["final"]["ExecMainPID"])
             and n["final"]["ExecMainStatus"]=="0" and n["final"]["MainPID"]=="0","NUMERICAL_RECEIPT_INVALID")
        receipt["numeric_receipt_sha256"]=sha(p)
    except Exception as exc:
        receipt["errors"].append(str(exc))
    finally:
        if invocation:
            try:
                p=h["show"](unit)
                need(p.get("InvocationID")==invocation,"CLEANUP_INVOCATION_MISMATCH")
                if p.get("ActiveState") in ("active","activating","deactivating"):
                    h["cmd"]([h["SYSTEMCTL"],"--user","stop","--",unit],timeout=5)
                need(group is not None and inode is not None and members,"CLEANUP_IDENTITY_MISSING")
                receipt.update(h["observe_end"](group,inode,members,5))
                receipt["cleanup_verified"]=True
                end=h["show"](unit);receipt["final"]=end
                if end.get("InvocationID")==invocation and end.get("ActiveState")=="failed":
                    h["cmd"]([h["SYSTEMCTL"],"--user","reset-failed","--",unit])
            except Exception as exc:receipt["errors"].append("CLEANUP:"+str(exc))
        if test is not None and test.poll() is None:
            # Cargo is the local test launcher; the managed sensor has its own cap.
            # Do not claim descendant cleanup if the Rust test did not exit.
            try:receipt["rust_exit"]=test.wait(timeout=5)
            except subprocess.TimeoutExpired:
                test.kill();test.wait(timeout=2)
                receipt["errors"].append("RUST_TEST_EXIT_UNVERIFIED")
    receipt["gpu_compute_launched"]=(root/"gpu-grant.json").exists()
    # The managed worker might survive an interrupted relay until its fixed
    # runtime cap. Never continue or claim cleanup without exact proof.
    if not (root/"numeric-receipt.json").is_file() and (root/"gpu-admission.json").is_file():
        try:
            g=json.loads((root/"gpu-admission.json").read_bytes())
            unit2=g["unit"]; prior=g["initial"]; now=h["show"](unit2)
            if now.get("InvocationID")==prior["InvocationID"] and now.get("ActiveState") in ("active","activating","deactivating"):
                h["cmd"]([h["SYSTEMCTL"],"--user","stop","--",unit2],timeout=5)
            group2=h["cgroup_path"](unit2,prior["ControlGroup"])
            receipt["failed_worker_cleanup"]=h["observe_end"](group2,tuple(g["cgroup_inode"]),[g["member"]],5)
        except Exception as exc:
            receipt["errors"].append("GPU_WORKER_CLEANUP:"+str(exc))
    (root/"sensor.raw").write_bytes(sensor_wire)
    if not receipt["errors"]:
        try:
            receipt["sensor_raw_samples"]=validate_sensor_capture(sensor_wire,paced.received,baseline)
            if full:need((root/"sensor.raw").read_bytes()!=(root/"actual-output.i64le").read_bytes(),"SENSOR_OUTPUT_COLLISION")
        except Exception as exc:receipt["errors"].append("SENSOR_CUSTODY:"+str(exc))
    receipt["raw_sha256"]={str(p.relative_to(root)):sha(p) for p in sorted(root.rglob("*")) if p.is_file()}
    ok=not receipt["errors"] and receipt["cleanup_verified"] and receipt.get("rust_exit")==0 and "numeric_receipt_sha256" in receipt
    prefix="E28_CPU_STAGE1_REHEARSAL" if rehearsal else "E28_GPU_STAGE1"
    receipt["status"]=prefix+("_CASE_PASS" if ok else "_BLOCKED")
    p=root/"receipt.json";p.write_text(json.dumps(receipt,indent=2,sort_keys=True)+"\n")
    print(json.dumps(dict(status=receipt["status"],receipt=str(p),sha256=sha(p),
                     cleanup_verified=receipt["cleanup_verified"],errors=receipt["errors"],live_authorized=not rehearsal)))
    return 0 if receipt["status"].endswith("CASE_PASS") else 1

if __name__=="__main__":
    need(sys.argv[1:] in (["--owner-stage1-case"],["--rehearse-cpu-only"]),"EXPLICIT_STAGE1_CASE_REQUIRED")
    sys.exit(qualify_stage1(sys.argv[1:]==["--rehearse-cpu-only"]))
