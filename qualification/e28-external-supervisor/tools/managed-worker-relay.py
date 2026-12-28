#!/usr/bin/env python3
"""Trusted, fixture-only relay from Rust IPC to one transient user-systemd worker."""
import argparse
import hashlib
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
MODES = ("pass", "nonzero", "early", "trailing", "stall_tree")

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

def main(mode):
    need(os.getuid() == os.geteuid() == 1000, "OWNER_REQUIRED")
    os.umask(0o077)
    need(hashlib.sha256(HARNESS.read_bytes()).hexdigest() == HARNESS_HASH,
         "HARNESS_HASH_MISMATCH")
    h = runpy.run_path(str(HARNESS), run_name="managed_fixture_helpers")
    need(h["sha"](h["WORKER"]) == h["WORKER_SHA"], "WORKER_HASH_MISMATCH")
    tree = h["tree_helpers"]()
    need(h["command"](["/usr/bin/stat","-fc","%T","/sys/fs/cgroup"]).stdout.strip()=="cgroup2fs",
         "CGROUP_V2_REQUIRED")
    job = outer_frame()
    need(re.fullmatch(rb"JOB [A-Za-z0-9:._-]{1,80} [A-Za-z0-9:._-]{1,80} [A-Za-z0-9:._-]{1,80} [0-9a-f]{64} [1-9][0-9]{0,9}\n",job),
         "JOB_BINDING_INVALID")
    expected=b"RESULT "+job[4:-1]+b" PASS 0 0\n"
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
                     "--property=StandardError=null","--",h["PYTHON"],"-I","-B",str(HARNESS),
                     "--fixture",mode,address])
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
                    if mode=="stall_tree":
                        end=time.monotonic()+3
                        while time.monotonic()<end:
                            ids=[int(v) for v in (group/"cgroup.procs").read_text().split()]
                            children=[tree["proc"](i) for i in ids if i!=pid]
                            if len(children)==1 and children[0] and children[0]["ppid"]==pid and children[0]["session"]==children[0]["pid"] and children[0]["sigterm_ignored"]:
                                child=children[0]
                                need(child["uid"]==uid and child["cgroup"]==initial["ControlGroup"],
                                     "DESCENDANT_SCOPE_MISMATCH")
                                members.append(child)
                                break
                            time.sleep(0.025)
                        need(len(members)==2,"DESCENDANT_UNVERIFIED")
                    data,eof=h["receive"](peer,deadline,eof=True)
                    final=h["wait_terminal"](unit,inv,deadline)
                    valid=h["terminal_matches"](data,eof,expected,final,pid,inv)
                    need(show(unit).get("InvocationID")==inv,"STOP_INVOCATION_CHANGED")
                    cmd([h["CTL"],"--user","stop","--",unit])
                    cleanup=tree["observe_end"](group,inode,members,4)
                    need(valid and cleanup["all_exact_pids_gone"],"MANAGED_RESULT_OR_CLEANUP_REJECTED")
                    witness=f"CONTAINED {inv} {pid} {member['start_ticks']} {cleanup['cgroup_state']} ZERO\n".encode()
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
    parser.add_argument("--mode",required=True,choices=MODES)
    args=parser.parse_args()
    try:
        main(args.mode)
    except Exception as exc:
        print(f"MANAGED_FIXTURE_REFUSED:{exc}",file=sys.stderr)
        sys.exit(1)

