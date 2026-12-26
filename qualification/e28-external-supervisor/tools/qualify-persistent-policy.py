#!/usr/bin/env python3
"""Managed read-only sensor relay for the explicitly ignored Rust policy test."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import select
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
SENSOR_SHA="e3e61f700b61d8ecf065e43e7b104455e623af0639d50720f33ef898fbeb4a17"

def need(ok,why):
    if not ok:raise RuntimeError(why)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

HELD_ELF=Path("/home/alex/smartresponse/e28-cuda-values-offline-results.cTEDBj/target-cuda-worker-build/debug/e28-worker")
HELD_HASH="34d0225b84e085289226377f2d65be733d9687a3ff7c01cfd4bda7117b43b2f0"
HELD_SCRIPT_SHA="c7c209da4cd95b611cfdf20cb5a81ea485b2c8c47a8bb0c69794f20676dc843e"
HELD_HARNESS_SHA="6ccf8a8f61dccdf7f08f5a9addd4404a5244db1e3bdeb69ed4c9042fcaa04979"
HELD_JOB=b"JOB e28-held-supervised-qualification e28-ternary-first 00000000:01:00.0 c684e89b05e7006741978aaa987b4d88d0302adb6a1e21726b112eed40139eee 1\n"

def stage_held(root):
    held=root/"held";held.mkdir(mode=0o700)
    for name,expected in (("held-cuda-admission.py",HELD_SCRIPT_SHA),
                          ("qualify-contained-ipc.py",HELD_HARNESS_SHA),
                          ("qualify-process-tree.py",TREE_SHA)):
        source=SELF.with_name(name)
        need(sha(source)==expected,"HELD_HELPER_HASH_MISMATCH")
        shutil.copyfile(source,held/name)
        need(sha(held/name)==expected,"HELD_STAGED_HELPER_MISMATCH")
    need(HELD_ELF.stat().st_size==6378160 and sha(HELD_ELF)==HELD_HASH,"HELD_ELF_HASH_MISMATCH")
    shutil.copyfile(HELD_ELF,held/"e28-worker")
    (held/"e28-worker").chmod(0o500)
    need(sha(held/"e28-worker")==HELD_HASH,"HELD_STAGED_ELF_MISMATCH")
    return held

def verify_held(held):
    p=held/"held-admission-receipt.json"
    r=json.loads(p.read_bytes())
    need(r["status"]=="E28_EXACT_HELD_BINARY_PASS" and r["binary_sha256"]==HELD_HASH
         and r["worker_commit"]=="885988c79b9f1ff9e46aefb10f53486f93f85853"
         and r["supervisor_commit"]=="442bb61ae5c9b41d56351ca2bc68f85055ca3180"
         and r["script_sha256"]==HELD_SCRIPT_SHA and r["outer_job_sha256"]==hashlib.sha256(HELD_JOB).hexdigest(),
         "HELD_RECEIPT_IDENTITY")
    need(not r["worker_ready"] and not r["go_forwarded"] and not r["gpu_invoked"] and not r["production_mutation"],
         "HELD_GRANT_FORBIDDEN")
    need(r["initial"]["InvocationID"]==r["final"]["InvocationID"]
         and int(r["initial"]["MainPID"])==r["peer"]["pid"]==int(r["final"]["ExecMainPID"])
         and r["final"]["ExecMainStatus"]=="1" and r["final"]["MainPID"]=="0"
         and r["binary_stdout_bytes"]==0 and r["binary_stderr"]=="LIVE_QUALIFICATION_DISABLED"
         and r["binary_eof"] and r["all_exact_pids_gone"] and r["cgroup_state"] in ("empty","removed"),
         "HELD_CLEANUP_OR_DENIAL_UNVERIFIED")
    return sha(p)

def qualify(held_mode=False,numeric_mode=False):
    need(os.getuid()==os.geteuid()==1000,"OWNER_REQUIRED")
    os.umask(0o077)
    root=Path(os.environ["E28_PERSISTENT_EVIDENCE"])
    need(root.is_absolute() and root.is_dir() and not list(root.iterdir()),"EVIDENCE_DIR")
    journal=root/"journal";journal.mkdir(mode=0o700)
    held=stage_held(root) if held_mode else None
    tree=SELF.with_name("qualify-process-tree.py")
    sensor=SELF.with_name("qualify-sensor-stream.py")
    need(sha(tree)==TREE_SHA and sha(sensor)==SENSOR_SHA,"HELPER_HASH_MISMATCH")
    h=runpy.run_path(str(tree),run_name="e28_tree_helpers")
    unit="e28-persistent-"+uuid.uuid4().hex+".service"
    receipt=dict(schema=1,unit=unit,errors=[],live_authorized=False,gpu_compute_launched=False,
                 production_mutation=False,cleanup_verified=False)
    invocation=None;group=None;inode=None;members=[];test=None
    raw=bytearray()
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
                if held is not None:env["E28_HELD_FIXTURE_DIR"]=str(held)
                if numeric_mode:env["E28_NUMERIC_RECEIPT"]=str(root/"numeric-receipt.json")
                case=("owner_persistent_held_cuda_no_compute" if held_mode else
                      "owner_persistent_numerical_cpu_no_compute" if numeric_mode else "owner_persistent_policy_no_compute")
                # The only Rust case is the exact ignored harmless worker policy. Compile before sensor start.
                test=subprocess.Popen(["cargo","test","--offline","--lib",
                    "native_collector::tests::"+case,"--","--ignored","--exact","--nocapture"],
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
                        while time.monotonic()<deadline:
                            ready,_,_=select.select([outer,inner],[],[],min(.2,max(0,deadline-time.monotonic())))
                            if outer in ready:
                                try:
                                    need(outer.recv(1)==b"","UNEXPECTED_RUST_INPUT")
                                    receipt["rust_close_kind"]="eof"
                                except ConnectionResetError:
                                    # Deadline stop may leave unread samples in the socket.
                                    # Reset is not proof of successful Rust policy completion.
                                    receipt["rust_close_kind"]="reset"
                                break
                            if inner in ready:
                                data=inner.recv(4096)
                                need(data,"SENSOR_EARLY_EOF")
                                need(len(raw)+len(data)<65536,"SENSOR_STREAM_CAP")
                                raw.extend(data)
                                try:outer.sendall(data)
                                except (BrokenPipeError,ConnectionResetError):
                                    receipt["rust_close_kind"]="send_closed"
                                    break
                        need(receipt.get("rust_close_kind"),"RELAY_DEADLINE")
        receipt["rust_exit"]=test.wait(timeout=5)
        need(receipt["rust_exit"]==0,"RUST_POLICY_FAILED")
        if held is not None:receipt["held_receipt_sha256"]=verify_held(held)
        if numeric_mode:
            p=root/"numeric-receipt.json";n=json.loads(p.read_bytes())
            need(n["status"]=="E28_CPU_NUMERICAL_RELAY_PASS" and n["worker_kind"]=="cpu_scalar_only"
                 and not n["gpu_invoked"] and n["go_forwarded"] and n["actual_values"]==[157,40]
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
    (root/"sensor.raw").write_bytes(raw)
    receipt["raw_sha256"]={str(p.relative_to(root)):sha(p) for p in sorted(root.rglob("*")) if p.is_file()}
    ok=not receipt["errors"] and receipt["cleanup_verified"] and receipt.get("rust_exit")==0 and (not held_mode or "held_receipt_sha256" in receipt) and (not numeric_mode or "numeric_receipt_sha256" in receipt)
    prefix="E28_PERSISTENT_MANAGED_HELD" if held_mode else "E28_PERSISTENT_MANAGED_NUMERICAL" if numeric_mode else "E28_PERSISTENT_MANAGED_POLICY"
    receipt["status"]=prefix+("_PASS_NO_COMPUTE" if ok else "_BLOCKED")
    p=root/"receipt.json";p.write_text(json.dumps(receipt,indent=2,sort_keys=True)+"\n")
    print(json.dumps(dict(status=receipt["status"],receipt=str(p),sha256=sha(p),
                     cleanup_verified=receipt["cleanup_verified"],errors=receipt["errors"],live_authorized=False)))
    return 0 if receipt["status"].endswith("PASS_NO_COMPUTE") else 1

if __name__=="__main__":
    need(sys.argv[1:] in (["--qualify"],["--qualify-held"],["--qualify-numerical"]),"EXPLICIT_QUALIFICATION_REQUIRED")
    sys.exit(qualify(sys.argv[1]=="--qualify-held",sys.argv[1]=="--qualify-numerical"))
