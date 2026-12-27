#!/usr/bin/env python3
"""Exact separately approved owner Stage 1 GPU candidate relay."""
import argparse
import hashlib
import json
import struct as binary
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

SELF = Path(__file__).resolve()
HARNESS = SELF.with_name("qualify-contained-ipc.py")
ELF=SELF.with_name("stage1-worker")
ELF_HASH="02d7446f53f296b03814e6e5921a3ddf5da429ff638c35860e2cc745a6e1c5e5"
ELF_BYTES=6686048
WORKER_COMMIT="e4a396612a735787d2c145458c9e56334c998fc3"
HARNESS_HASH = "6ccf8a8f61dccdf7f08f5a9addd4404a5244db1e3bdeb69ed4c9042fcaa04979"
def scalar(job):
    fields=job.decode("ascii").strip().split(" ")
    need(len(fields)==6 and fields[0]=="JOB" and fields[1]=="e28-gold-stage1-20261227" and fields[3]=="00000000:01:00.0" and fields[5]=="1","NUMERIC_BINDING")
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
        # settimeout() sets O_NONBLOCK on the underlying socket. The
        # Rust worker uses blocking stdio and must wait for the explicit GO.
        peer.setblocking(True)
        os.dup2(peer.fileno(),0)
        os.dup2(peer.fileno(),1)
        peer.close()
        need(os.execve in os.supports_fd,"FD_EXEC_UNAVAILABLE")
        # No path lookup between verification and exec; exact held ELF only.
        os.execve(fd,[str(ELF),"--e28-stage1-owner-candidate"],{"PATH":"/usr/bin:/bin","LC_ALL":"C"})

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

def main():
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
    values=scalar(job)
    expected=b"RESULT "+job[4:-1]+b" PASS 0 0\n"+("VALUES "+" ".join(map(str,values))+"\n").encode("ascii")
    receipt_path=Path(os.environ["E28_NUMERIC_RECEIPT"])
    need(receipt_path.is_absolute() and receipt_path.parent.is_dir() and not receipt_path.exists(),"NUMERIC_RECEIPT_CUSTODY")
    initial_fd=checked_elf()
    os.close(initial_fd)
    unit="e28-stage1-"+uuid.uuid4().hex+".service"
    admission=receipt_path.with_name("gpu-admission.json")
    grant=receipt_path.with_name("gpu-grant.json")
    stderr_path=str(receipt_path.with_name("gpu-worker.stderr"))
    need(not admission.exists() and not grant.exists(), "ADMISSION_CUSTODY")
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
                     "--launch",address,stderr_path])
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
                    with admission.open("x") as f:
                        json.dump(dict(unit=unit,initial=initial,member=member,cgroup_inode=list(inode),
                                       binary_sha256=ELF_HASH,worker_commit=WORKER_COMMIT),f)
                    h["send"](peer,b"ADMIT\n",deadline)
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
                    with grant.open("x") as f:
                        json.dump(dict(unit=unit,invocation=inv,job=job.decode("ascii").rstrip(),grant_attempted=True),f)
                    h["send"](peer,b"GO\n",deadline)
                    data,eof=h["receive"](peer,deadline,eof=True)
                    final=h["wait_terminal"](unit,inv,deadline)
                    valid=h["terminal_matches"](data,eof,expected,final,pid,inv)
                    need(show(unit).get("InvocationID")==inv,"STOP_INVOCATION_CHANGED")
                    cmd([h["CTL"],"--user","stop","--",unit])
                    cleanup=tree["observe_end"](group,inode,members,4)
                    need(valid and cleanup["all_exact_pids_gone"],"MANAGED_RESULT_OR_CLEANUP_REJECTED")
                    err=Path(stderr_path)
                    need(err.is_file() and not err.is_symlink() and err.stat().st_size==0,"WORKER_STDERR_NONEMPTY")
                    witness=f"CONTAINED {inv} {pid} {member['start_ticks']} {cleanup['cgroup_state']} ZERO\n".encode()
                    receipt=dict(status="E28_GPU_STAGE1_RELAY_PASS",worker_kind="cuda_packed_sm75",
                        gpu_invoked=True,binary_sha256=ELF_HASH,worker_commit=WORKER_COMMIT,go_forwarded=True,job=job.decode("ascii").rstrip(),
                        actual_values=[int(v) for v in data.decode("ascii").splitlines()[1].split(" ")[1:]],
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
    emit(data+witness)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    modes=parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--relay",action="store_true")
    modes.add_argument("--launch",nargs=2)
    args=parser.parse_args()
    try:
        if args.relay:main()
        else:launch(*args.launch)
    except Exception as exc:
        reason=f"MANAGED_GPU_STAGE1_REFUSED:{exc}"
        if args.relay:
            # Rust deliberately discards relay stderr; preserve the reason in
            # the same isolated owner evidence directory, never stdout.
            try:
                receipt=Path(os.environ["E28_NUMERIC_RECEIPT"])
                need(receipt.is_absolute() and receipt.parent.is_dir(),"ERROR_RECEIPT_CUSTODY")
                with receipt.with_name("gpu-relay-error.json").open("x") as evidence:
                    json.dump(dict(status="RELAY_BLOCKED",reason=reason[:512]),evidence);evidence.write("\n")
            except Exception:
                pass
        print(reason,file=sys.stderr)
        sys.exit(1)
