#!/usr/bin/env python3
"""Admit only the exact previously built, statically held E28 ELF; no GPU launch."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import socket
import stat
import struct
import sys
import tempfile
import time
import uuid

SELF=Path(__file__).resolve()
ROOT=SELF.parent
ELF=ROOT/"e28-worker"
HARNESS=ROOT/"qualify-contained-ipc.py"
ELF_HASH="34d0225b84e085289226377f2d65be733d9687a3ff7c01cfd4bda7117b43b2f0"
ELF_BYTES=6378160
HARNESS_HASH="6ccf8a8f61dccdf7f08f5a9addd4404a5244db1e3bdeb69ed4c9042fcaa04979"
WORKER_COMMIT="885988c79b9f1ff9e46aefb10f53486f93f85853"
SUPERVISOR_COMMIT="442bb61ae5c9b41d56351ca2bc68f85055ca3180"
PCI="00000000:01:00.0"

def need(ok,why):
    if not ok:
        raise RuntimeError(why)

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def checked_elf():
    fd=os.open(ELF,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
    try:
        before=os.fstat(fd)
        need(stat.S_ISREG(before.st_mode) and before.st_uid==1000 and
             stat.S_IMODE(before.st_mode)==0o500 and before.st_nlink==1 and
             before.st_size==ELF_BYTES,"ELF_CUSTODY_INVALID")
        h=hashlib.sha256()
        prefix=os.read(fd,4)
        need(prefix==b"\x7fELF","NOT_ELF")
        h.update(prefix)
        while True:
            block=os.read(fd,65536)
            if not block:
                break
            h.update(block)
        after=os.fstat(fd)
        need(h.hexdigest()==ELF_HASH and
             (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)==
             (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns),
             "ELF_HASH_OR_IDENTITY_CHANGED")
        os.lseek(fd,0,os.SEEK_SET)
        return fd
    except BaseException:
        os.close(fd)
        raise

def launch(address,stderr_path):
    need(os.getuid()==os.geteuid()==1000,"OWNER_REQUIRED")
    fd=checked_elf()
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as peer:
        peer.settimeout(5)
        peer.connect(address)
        # Admission handshake belongs to the launcher, not Worker READY/GO.
        token=bytearray()
        while len(token)<6:
            chunk=peer.recv(6-len(token))
            need(chunk,"ADMISSION_EOF")
            token.extend(chunk)
        need(token==b"ADMIT\n","ADMISSION_REFUSED")
        err=os.open(stderr_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
        os.dup2(err,2)
        os.close(err)
        os.dup2(peer.fileno(),0)
        os.dup2(peer.fileno(),1)
        peer.close()
        need(os.execve in os.supports_fd,"FD_EXEC_UNAVAILABLE")
        # No path lookup between verification and exec; exact held ELF only.
        os.execve(fd,[str(ELF)],{"PATH":"/usr/bin:/bin","LC_ALL":"C","CUDA_VISIBLE_DEVICES":""})

def relay(record):
    need(os.getuid()==os.geteuid()==1000,"OWNER_REQUIRED")
    need(digest(HARNESS)==HARNESS_HASH,"HARNESS_HASH_MISMATCH")
    h=runpy.run_path(str(HARNESS),run_name="held_helpers")
    tree=h["tree_helpers"]()
    initial_fd=checked_elf()
    os.close(initial_fd)
    # This test uses the Rust supervisor's existing synthetic binding. The
    # held ELF receives no JOB and no GO at all; it must autonomously refuse.
    job=sys.stdin.buffer.readline(513)
    need(re.fullmatch(rb"JOB [A-Za-z0-9:._-]{1,80} [A-Za-z0-9:._-]{1,80} [A-Za-z0-9:._-]{1,80} [0-9a-f]{64} [1-9][0-9]{0,9}\n",job),"OUTER_JOB_INVALID")
    record["outer_job_sha256"]=hashlib.sha256(job).hexdigest()
    show=h["show"]
    cmd=h["command"]
    unit="e28-held-"+uuid.uuid4().hex+".service"
    record["unit"]=unit
    need(show(unit).get("LoadState")=="not-found","UNIT_COLLISION")
    inv=None
    deadline=time.monotonic()+13
    with tempfile.TemporaryDirectory(prefix="e28-held-") as d:
        address=str(Path(d)/"peer.sock")
        stderr_path=str(Path(d)/"binary.err")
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
                     "--launch",address,stderr_path])
                initial=show(unit)
                h["verify_context"](unit,initial)
                inv=initial["InvocationID"]
                record["initial"]=initial
                peer,_=listener.accept()
                with peer:
                    pid,uid,_=struct.unpack("3i",peer.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                    need(uid==1000 and pid==int(initial["MainPID"]),"PEER_PID_MISMATCH")
                    member=tree["proc"](pid)
                    need(member and member["uid"]==uid and member["cgroup"]==initial["ControlGroup"],"PEER_CGROUP_MISMATCH")
                    group=tree["cgroup_path"](unit,initial["ControlGroup"])
                    st=group.stat()
                    inode=(st.st_dev,st.st_ino)
                    need(tree["populated"]((group/"cgroup.events").read_text()),"CGROUP_NOT_POPULATED")
                    need(show(unit).get("InvocationID")==inv,"INVOCATION_CHANGED")
                    record["peer"]=member
                    h["send"](peer,b"ADMIT\n",deadline)
                    data,eof=h["receive"](peer,deadline,eof=True)
                    final=h["wait_terminal"](unit,inv,deadline)
                    record["final"]=final
                    need(eof and data==b"" and final.get("ExecMainPID")==str(pid) and
                         final.get("MainPID")=="0" and final.get("ExecMainCode")=="1" and
                         final.get("ExecMainStatus")=="1" and final.get("Result")=="exit-code",
                         "HELD_BINARY_EXIT_UNVERIFIED")
                    err=Path(stderr_path)
                    st=err.stat(follow_symlinks=False)
                    need(stat.S_ISREG(st.st_mode) and st.st_uid==1000 and st.st_nlink==1 and
                         stat.S_IMODE(st.st_mode)==0o600 and st.st_size==len(b"LIVE_QUALIFICATION_DISABLED\n") and
                         err.read_bytes()==b"LIVE_QUALIFICATION_DISABLED\n","STATIC_HOLD_UNVERIFIED")
                    need(show(unit).get("InvocationID")==inv,"STOP_INVOCATION_CHANGED")
                    cmd([h["CTL"],"--user","stop","--",unit])
                    record.update(tree["observe_end"](group,inode,[member],4))
                    record.update(binary_stdout_bytes=0,binary_stderr="LIVE_QUALIFICATION_DISABLED",
                                  binary_eof=True,worker_ready=False,go_forwarded=False)
            finally:
                if inv:
                    end=show(unit)
                    if end.get("InvocationID")==inv:
                        if end.get("ActiveState") in ("active","activating","deactivating"):
                            cmd([h["CTL"],"--user","stop","--",unit])
                        end=show(unit)
                        if end.get("InvocationID")==inv and end.get("ActiveState")=="failed":
                            cmd([h["CTL"],"--user","reset-failed","--",unit])

def main():
    os.umask(0o077)
    record=dict(schema=1,worker_commit=WORKER_COMMIT,supervisor_commit=SUPERVISOR_COMMIT,
                binary_sha256=ELF_HASH,script_sha256=digest(SELF),gpu_invoked=False,
                production_mutation=False)
    try:
        relay(record)
        record["status"]="E28_EXACT_HELD_BINARY_PASS"
    except Exception as exc:
        record.update(status="E28_EXACT_HELD_BINARY_UNVERIFIED",error=str(exc))
    with (ROOT/"held-admission-receipt.json").open("x") as out:
        json.dump(record,out,sort_keys=True,indent=2)
        out.write("\n")
    # Always refuse the outer live protocol. No READY means Rust cannot GO,
    # and no contained success witness is emitted even if the hold is proven.
    return 1

if __name__=="__main__":
    p=argparse.ArgumentParser()
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument("--relay",action="store_true")
    group.add_argument("--launch",nargs=2)
    args=p.parse_args()
    if args.relay:
        sys.exit(main())
    launch(*args.launch)

