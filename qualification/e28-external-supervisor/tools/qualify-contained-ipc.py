#!/usr/bin/env python3
"""Owner-run synthetic managed worker IPC fixture. No CUDA or production service."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
import uuid

SELF = Path(__file__).resolve()
TREE = SELF.with_name("qualify-process-tree.py")
WORKER = SELF.with_name("worker.py")
TREE_SHA = "da3a9ff472811cd1bf6e1125d9e44f63235790649e66f2bd3c526d4a433a02d2"
WORKER_SHA = "7bd1a1b06f9a7ac0876779c4807b7e454c334672900b654754f509f6aa91f5ab"
PYTHON = "/usr/bin/python3"
CTL = "/usr/bin/systemctl"
RUN = "/usr/bin/systemd-run"
LIMIT = 512
MODES = ("pass", "nonzero", "early", "trailing", "stall_tree")
PROPS = ("Id", "LoadState", "ActiveState", "SubState", "Result", "InvocationID",
         "ControlGroup", "MainPID", "ExecMainPID", "ExecMainCode", "ExecMainStatus",
         "KillMode", "SendSIGKILL", "Delegate", "Restart", "Type", "RuntimeMaxUSec",
         "TimeoutStopUSec", "NoNewPrivileges", "TasksMax", "Transient", "RemainAfterExit")

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def need(ok, reason):
    if not ok:
        raise RuntimeError(reason)

def command(args, timeout=3, allow=False):
    r = subprocess.run(args, text=True, capture_output=True, timeout=timeout, check=False)
    need(allow or r.returncode == 0, f"MANAGER_COMMAND_FAILED:{Path(args[0]).name}:{r.returncode}:{r.stderr[:300]}")
    return r

def show(unit):
    r = command([CTL, "--user", "show", "--no-pager",
                 *[f"--property={p}" for p in PROPS], "--", unit], allow=True)
    data = {}
    for line in r.stdout.splitlines():
        k, sep, v = line.partition("=")
        need(sep and k in PROPS and k not in data, "BAD_MANAGER_PROPERTIES")
        data[k] = v
    need(r.returncode == 0 or data.get("LoadState") == "not-found", "MANAGER_READ_FAILED")
    return data

def timeout_at(deadline):
    remaining = deadline - time.monotonic()
    need(remaining > 0, "IPC_DEADLINE")
    return remaining

def receive(sock, deadline, *, eof=False):
    data = bytearray()
    while True:
        sock.settimeout(timeout_at(deadline))
        chunk = sock.recv(LIMIT + 1 - len(data))
        if not chunk:
            return bytes(data), True
        data.extend(chunk)
        need(len(data) <= LIMIT, "IPC_OVERSIZE")
        if not eof and b"\n" in data:
            return bytes(data), False

def send(sock, frame, deadline):
    need(len(frame) <= LIMIT, "IPC_FRAME_OVERSIZE")
    sock.settimeout(timeout_at(deadline))
    sock.sendall(frame)

def terminal_matches(data, eof, expected, props, pid, invocation):
    return (eof and data == expected and props.get("InvocationID") == invocation
            and props.get("ExecMainPID") == str(pid) and props.get("MainPID") == "0"
            and props.get("ExecMainCode") == "1" and props.get("ExecMainStatus") == "0"
            and props.get("Result") == "success" and props.get("ActiveState") == "active"
            and props.get("SubState") == "exited")

def tree_helpers():
    need(sha(TREE) == TREE_SHA, "TREE_HELPER_HASH_MISMATCH")
    return runpy.run_path(str(TREE), run_name="e28_tree_helpers")

def verify_context(unit, p):
    expected = dict(Id=unit, LoadState="loaded", ActiveState="active", Type="exec",
                    KillMode="control-group", SendSIGKILL="yes", Delegate="no",
                    Restart="no", RuntimeMaxUSec="8s", TimeoutStopUSec="1s",
                    NoNewPrivileges="yes", TasksMax="8", Transient="yes",
                    RemainAfterExit="yes")
    need(all(p.get(k) == v for k,v in expected.items()), "MANAGED_UNIT_CONTRACT_MISMATCH")
    need(re.fullmatch(r"[0-9a-f]{32}", p.get("InvocationID","")) and
         p["InvocationID"] != "0"*32, "INVOCATION_UNVERIFIED")
    need(int(p.get("MainPID","0")) > 1, "MAIN_PID_MISSING")

def wait_terminal(unit, invocation, deadline):
    while time.monotonic() < deadline:
        p = show(unit)
        need(p.get("InvocationID") == invocation, "INVOCATION_CHANGED")
        if p.get("MainPID") == "0" and (p.get("SubState") == "exited" or
                                        p.get("ActiveState") == "failed"):
            return p
        time.sleep(0.025)
    raise RuntimeError("MANAGER_EXIT_WITNESS_MISSING")

def fixture(mode, address):
    need(os.getuid() == os.geteuid() == 1000, "OWNER_REQUIRED")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
        peer.connect(address)
        if mode != "stall_tree":
            need(sha(WORKER)==WORKER_SHA,"WORKER_FIXTURE_HASH_MISMATCH")
            os.dup2(peer.fileno(), 0)
            os.dup2(peer.fileno(), 1)
            peer.close()
            os.execv(PYTHON, [PYTHON, "-I", "-B", str(WORKER), mode])
        job, eof = receive(peer, time.monotonic()+4)
        need(not eof and job.startswith(b"JOB ") and job.endswith(b"\n"), "JOB_INVALID")
        peer.sendall(b"READY\n")
        grant, eof = receive(peer,time.monotonic()+4)
        need(not eof and grant == b"GO\n", "GRANT_INVALID")
        child = subprocess.Popen([PYTHON, "-I", "-B", str(SELF), "--detached-fixture"],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
        child.wait(timeout=30)

def case(mode, record, helpers):
    unit = "e28-ipc-" + uuid.uuid4().hex + ".service"
    record.update(mode=mode, unit=unit, launch_granted=False)
    need(show(unit).get("LoadState") == "not-found", "UNIT_COLLISION")
    invocation = None
    deadline = time.monotonic() + 13
    members = []
    with tempfile.TemporaryDirectory(prefix="e28-ipc-") as directory:
        address = str(Path(directory)/"peer.sock")
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
            listener.bind(address)
            listener.listen(1)
            listener.settimeout(4)
            try:
                command([RUN, "--user", "--quiet", f"--unit={unit}",
                         "--service-type=exec", "--property=KillMode=control-group",
                         "--property=SendSIGKILL=yes", "--property=Delegate=no",
                         "--property=Restart=no", "--property=RuntimeMaxSec=8s",
                         "--property=TimeoutStopSec=1s", "--property=TasksMax=8",
                         "--property=NoNewPrivileges=yes", "--property=RemainAfterExit=yes",
                         "--property=StandardOutput=null", "--property=StandardError=null",
                         "--", PYTHON, "-I", "-B", str(SELF), "--fixture", mode, address])
                initial = show(unit)
                verify_context(unit, initial)
                invocation = initial["InvocationID"]
                record["initial"] = initial
                peer, _ = listener.accept()
                with peer:
                    pid, uid, _gid = struct.unpack("3i", peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                    need(uid == os.getuid() and pid == int(initial["MainPID"]), "PEER_MAIN_PID_MISMATCH")
                    group = helpers["cgroup_path"](unit, initial["ControlGroup"])
                    st = group.stat()
                    inode = (st.st_dev, st.st_ino)
                    member = helpers["proc"](pid)
                    need(member and member["uid"] == uid and member["cgroup"] == initial["ControlGroup"], "PEER_CGROUP_MISMATCH")
                    members.append(member)
                    need(helpers["populated"]((group/"cgroup.events").read_text()), "CGROUP_NOT_POPULATED")
                    need(show(unit).get("InvocationID") == invocation, "INVOCATION_CHANGED")
                    record.update(peer=member, cgroup_inode=list(inode))
                    binding = f"{uuid.uuid4().hex} synthetic 00000000:01:00.0 {'ab'*32} 1".encode()
                    expected = b"RESULT "+binding+b" PASS 0 0\n"
                    send(peer,b"JOB "+binding+b"\n",deadline)
                    ready, closed = receive(peer,deadline)
                    if mode == "early":
                        need(ready == expected and not closed, "EARLY_RESULT_NOT_OBSERVED")
                        data, eof = receive(peer,deadline,eof=True)
                        need(not data and eof, "EARLY_STREAM_NOT_CLOSED")
                        record["protocol"] = "EARLY_RESULT_REJECTED"
                        accepted = False
                    else:
                        need(ready == b"READY\n" and not closed, "READY_INVALID")
                        peer.setblocking(False)
                        try:
                            unexpected = peer.recv(1)
                        except BlockingIOError:
                            unexpected = None
                        finally:
                            peer.setblocking(True)
                        need(unexpected is None, "PRE_GRANT_DATA_OR_EOF")
                        send(peer,b"GO\n",deadline)
                        record["launch_granted"] = True
                        if mode == "stall_tree":
                            end = time.monotonic() + 3
                            while time.monotonic() < end:
                                ids = [int(v) for v in (group/"cgroup.procs").read_text().split()]
                                children = [helpers["proc"](i) for i in ids if i != pid]
                                if len(children)==1 and children[0] and children[0]["ppid"]==pid and children[0]["session"]==children[0]["pid"] and children[0]["sigterm_ignored"]:
                                    child = children[0]
                                    need(child["uid"]==uid and child["cgroup"]==initial["ControlGroup"], "DESCENDANT_SCOPE_MISMATCH")
                                    members.append(child)
                                    record["descendant"] = child
                                    break
                                time.sleep(0.025)
                            need(len(members)==2, "DETACHED_CHILD_UNVERIFIED")
                        data,eof = receive(peer,deadline,eof=True)
                        record["protocol"] = "RESULT_MATCH" if data==expected and eof else "RESULT_REJECTED"
                    final = wait_terminal(unit,invocation,deadline)
                    record["final"] = final
                    if mode != "early":
                        accepted = terminal_matches(data,eof,expected,final,pid,invocation)
                    if mode == "pass":
                        need(accepted,"VALID_RESULT_OR_EXIT_WITNESS_MISSING")
                    elif mode == "nonzero":
                        need(not accepted and data==expected and eof and final.get("ExecMainPID")==str(pid)
                             and final.get("ExecMainCode")=="1" and final.get("ExecMainStatus")=="7"
                             and final.get("Result")=="exit-code", "NONZERO_NOT_PROVEN")
                    elif mode == "trailing":
                        need(not accepted and data==expected+b"EXTRA\n" and eof, "TRAILING_NOT_REJECTED")
                    elif mode == "stall_tree":
                        need(not accepted and data==b"" and eof and final.get("Result")=="timeout"
                             and final.get("ExecMainPID")==str(pid), "MANAGED_TIMEOUT_NOT_PROVEN")
                    else:
                        need(not accepted and not record["launch_granted"], "EARLY_GRANT_INVALID")
                    record["result_accepted"] = accepted
                    need(show(unit).get("InvocationID")==invocation, "STOP_INVOCATION_CHANGED")
                    command([CTL,"--user","stop","--",unit])
                    record.update(helpers["observe_end"](group,inode,members,4))
                    record["status"] = "PASS"
            finally:
                if invocation:
                    end = show(unit)
                    if end.get("InvocationID") == invocation:
                        if end.get("ActiveState") in ("active","activating","deactivating"):
                            command([CTL,"--user","stop","--",unit])
                        end = show(unit)
                        if end.get("InvocationID")==invocation and end.get("ActiveState")=="failed":
                            command([CTL,"--user","reset-failed","--",unit])

def selftest():
    expected=b"RESULT token PASS 0 0\n"
    p=dict(InvocationID="inv",ExecMainPID="42",MainPID="0",ExecMainCode="1",
           ExecMainStatus="0",Result="success",ActiveState="active",SubState="exited")
    need(terminal_matches(expected,True,expected,p,42,"inv"),"VALID_EXIT_REJECTED")
    for k,v in (("InvocationID","other"),("ExecMainPID","43"),("MainPID","42"),
                ("ExecMainCode","2"),("ExecMainStatus","7"),("Result","timeout"),
                ("ActiveState","failed"),("SubState","running")):
        need(not terminal_matches(expected,True,expected,{**p,k:v},42,"inv"),"BAD_EXIT_ACCEPTED:"+k)
    need(not terminal_matches(expected,False,expected,p,42,"inv"),"MISSING_EOF_ACCEPTED")
    need(not terminal_matches(expected+b"EXTRA\n",True,expected,p,42,"inv"),"TRAILING_ACCEPTED")
    a,b=socket.socketpair()
    with a,b:
        b.sendall(expected); b.shutdown(socket.SHUT_WR)
        need(receive(a,time.monotonic()+1,eof=True)==(expected,True),"FIXTURE_EOF")
    a,b=socket.socketpair()
    with a,b:
        b.sendall(b"x"*513)
        try:
            receive(a,time.monotonic()+1,eof=True)
        except RuntimeError as exc:
            need(str(exc)=="IPC_OVERSIZE","WRONG_OVERSIZE_ERROR")
        else:
            raise RuntimeError("OVERSIZE_ACCEPTED")
    print("E28_CONTAINED_IPC_SELFTEST_PASS")

def qualify():
    need(os.getuid()==os.geteuid()==1000,"OWNER_REQUIRED")
    os.umask(0o077)
    helpers=tree_helpers()
    need(sha(WORKER)==WORKER_SHA,"WORKER_FIXTURE_HASH_MISMATCH")
    need(command(["/usr/bin/stat","-fc","%T","/sys/fs/cgroup"]).stdout.strip()=="cgroup2fs","CGROUP_V2_REQUIRED")
    command([CTL,"--user","show","--property=Version"])
    receipt=dict(schema=1,script_sha256=sha(SELF),tree_sha256=sha(TREE),worker_sha256=sha(WORKER),
                 uid=os.getuid(),gpu_invoked=False,production_mutation=False,cases=[])
    out=SELF.parent/("managed-ipc-receipt-"+uuid.uuid4().hex+".json")
    try:
        for mode in MODES:
            r={}
            receipt["cases"].append(r)
            case(mode,r,helpers)
        receipt["status"]="E28_CONTAINED_IPC_PASS"
    except Exception as exc:
        receipt.update(status="E28_CONTAINED_IPC_UNVERIFIED",error=str(exc))
    with out.open("x") as file:
        json.dump(receipt,file,sort_keys=True,indent=2); file.write("\n")
    print(json.dumps(dict(status=receipt["status"],receipt=str(out),sha256=sha(out),
                          cases=[dict(mode=r["mode"],status=r.get("status","UNVERIFIED")) for r in receipt["cases"]],
                          error=receipt.get("error"))))
    return 0 if receipt["status"]=="E28_CONTAINED_IPC_PASS" else 1

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--selftest",action="store_true")
    group.add_argument("--qualify",action="store_true")
    group.add_argument("--fixture",nargs=2)
    group.add_argument("--detached-fixture",action="store_true")
    args=parser.parse_args()
    if args.selftest:
        selftest()
    elif args.fixture:
        need(args.fixture[0] in MODES,"FIXTURE_MODE")
        fixture(*args.fixture)
    elif args.detached_fixture:
        need(os.getuid()==os.geteuid()==1000,"OWNER_REQUIRED")
        signal.signal(signal.SIGTERM,signal.SIG_IGN)
        time.sleep(30)
    else:
        sys.exit(qualify())

