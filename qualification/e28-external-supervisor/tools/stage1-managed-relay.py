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
INLINE_ELF=SELF.with_name("inline-stage1-worker")
INLINE_ELF_HASH="21d4cf8ded6a3cbe0cdcd18cd784211ea7c6d47eac312b8a2ee1b90b9bf93c02"
INLINE_ELF_BYTES=6828184
INLINE_WORKER_COMMIT="e80022ad35b718a04b1f3b53b18ccb9dcbbb7005"
FULL_ELF=SELF.with_name("full-stage1-worker")
FULL_ELF_HASH="9e7f5562a48c1e0c72c9d1d75bd5e34fafd88af8b4f49904f908a6850d770aea"
FULL_ELF_BYTES=6947368
FULL_WORKER_COMMIT="aa19af8039d5e5ce40e281b05b7733e9b65d7e6e"
FULL_LIMIT=22016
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

def guarded_scalar(job,full=False):
    fields=job.decode("ascii").rstrip("\n").split(" ")
    need(len(fields)==6 and fields[0]=="JOB" and fields[1]==("e28-gold-stage1-full-guarded-v1" if full else "e28-gold-stage1-inline-guarded-v1")
         and fields[3]=="00000000:01:00.0" and fields[5]=="1","GUARDED_BINDING")
    manifest=SELF.parent.parent/"fixtures/e28-matrix-v1.json"
    generator=SELF.with_name("stage2-matrix.py")
    need(hashlib.sha256(manifest.read_bytes()).hexdigest()=="c206639742e9312dc8063e70b2d12d680a35f98723caa17acb3a86104461ab08","MATRIX_HASH")
    need(hashlib.sha256(generator.read_bytes()).hexdigest()=="4965b06894ac58c7a58ab0398360ae6f5855b1d493ee4a9526eb20008f29a804","GENERATOR_HASH")
    registry={c["id"]:c for c in json.loads(manifest.read_text())["cases"] if c["stage"]==1 and c["transport"]==("full-output-receipt-required" if full else "inline-values")}
    need(fields[2] in registry,"GUARDED_FIXTURE")
    pin=registry[fields[2]]
    g=runpy.run_path(str(generator),run_name="inline_offline_oracle")
    c=next(c for c in g["fixtures"]() if c.id==fields[2])
    need(g["entry"](c)==pin and fields[4]==pin["y_sha256"],"GUARDED_FIXTURE_HASH")
    return list(g["oracle"](c))

def full_frame(values):
    need(17<=len(values)<=1280,"FULL_COUNT")
    return f"DATA i64le {len(values)} ".encode()+binary.pack("<"+"q"*len(values),*values).hex().encode()+b"\n"

def full_decode(data):
    line=data.splitlines()[1]
    fields=line.split(b" ")
    need(len(fields)==4 and fields[:2]==[b"DATA",b"i64le"],"FULL_FORMAT")
    count=int(fields[2])
    need(17<=count<=1280 and str(count).encode()==fields[2] and len(fields[3])==count*16 and
         re.fullmatch(rb"[0-9a-f]+",fields[3]),"FULL_COUNT_OR_HEX")
    raw=bytes.fromhex(fields[3].decode("ascii"))
    return list(binary.unpack("<"+"q"*count,raw)),raw

def receive_full(sock,deadline,expected_len):
    need(0<expected_len<=FULL_LIMIT-96,"FULL_LIMIT")
    data=bytearray()
    while True:
        remain=deadline-time.monotonic()
        need(remain>0,"FULL_IPC_DEADLINE")
        sock.settimeout(remain)
        chunk=sock.recv(min(4096,expected_len+1-len(data)))
        if not chunk:return bytes(data),True
        data.extend(chunk)
        need(len(data)<=expected_len,"FULL_IPC_OVERSIZE")

def elf_pin(guarded,full):
    if full:return FULL_ELF,FULL_ELF_HASH,FULL_ELF_BYTES,FULL_WORKER_COMMIT,"--e28-stage1-full-guarded-candidate"
    if guarded:return INLINE_ELF,INLINE_ELF_HASH,INLINE_ELF_BYTES,INLINE_WORKER_COMMIT,"--e28-stage1-inline-guarded-candidate"
    return ELF,ELF_HASH,ELF_BYTES,WORKER_COMMIT,"--e28-stage1-owner-candidate"

def checked_elf(guarded=False,full=False):
    path,sha,size,_,_=elf_pin(guarded,full)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
    try:
        before=os.fstat(fd)
        need(stat.S_ISREG(before.st_mode) and before.st_uid==1000 and
             stat.S_IMODE(before.st_mode)==0o500 and before.st_nlink==1 and
             before.st_size==size,"ELF_CUSTODY_INVALID")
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
        need(h.hexdigest()==sha and
             (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)==
             (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns),
             "ELF_HASH_OR_IDENTITY_CHANGED")
        os.lseek(fd,0,os.SEEK_SET)
        return fd
    except BaseException:
        os.close(fd)
        raise

def launch(address,stderr_path,guarded=False,full=False):
    need(os.getuid()==os.geteuid()==1000,"OWNER_REQUIRED")
    fd=checked_elf(guarded,full)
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
        path,_,_,_,arg=elf_pin(guarded,full)
        os.execve(fd,[str(path),arg],{"PATH":"/usr/bin:/bin","LC_ALL":"C"})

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
    expected=b"RESULT "+job[4:-1]+b" PASS 0 0\n"+(full_frame(values) if full else ("VALUES "+" ".join(map(str,values))+"\n").encode("ascii"))
    if guarded:expected+=b"GUARDS 1\n"
    need(len(expected)+96<=(FULL_LIMIT if full else 512),"GUARDED_WIRE_LIMIT")
    _,selected_hash,_,selected_commit,_=elf_pin(guarded,full)
    receipt_path=Path(os.environ["E28_NUMERIC_RECEIPT"])
    need(receipt_path.is_absolute() and receipt_path.parent.is_dir() and not receipt_path.exists(),"NUMERIC_RECEIPT_CUSTODY")
    initial_fd=checked_elf(guarded,full)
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
                     "--launch-full" if full else "--launch-inline" if guarded else "--launch",address,stderr_path])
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
                                       binary_sha256=selected_hash,worker_commit=selected_commit),f)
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
                    data,eof=receive_full(peer,deadline,len(expected)) if full else h["receive"](peer,deadline,eof=True)
                    final=h["wait_terminal"](unit,inv,deadline)
                    valid=h["terminal_matches"](data,eof,expected,final,pid,inv)
                    need(show(unit).get("InvocationID")==inv,"STOP_INVOCATION_CHANGED")
                    cmd([h["CTL"],"--user","stop","--",unit])
                    cleanup=tree["observe_end"](group,inode,members,4)
                    need(valid and cleanup["all_exact_pids_gone"],"MANAGED_RESULT_OR_CLEANUP_REJECTED")
                    err=Path(stderr_path)
                    need(err.is_file() and not err.is_symlink() and err.stat().st_size==0,"WORKER_STDERR_NONEMPTY")
                    witness=f"CONTAINED {inv} {pid} {member['start_ticks']} {cleanup['cgroup_state']} ZERO\n".encode()
                    if full:
                        actual,raw=full_decode(data)
                        need(actual==values,"FULL_VALUES")
                        with receipt_path.with_name("actual-output.i64le").open("xb") as f:f.write(raw)
                    else:
                        actual=[int(v) for v in data.decode("ascii").splitlines()[1].split(" ")[1:]]
                        raw=b""
                    receipt=dict(status="E28_GPU_STAGE1_RELAY_PASS",worker_kind="cuda_packed_sm75",
                        gpu_invoked=True,binary_sha256=selected_hash,worker_commit=selected_commit,go_forwarded=True,job=job.decode("ascii").rstrip(),
                        actual_values=actual,full_output=full,output_bytes_sha256=hashlib.sha256(raw).hexdigest() if full else None,
                        guard_checks=1 if guarded else None,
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
    modes.add_argument("--guarded-relay",action="store_true")
    modes.add_argument("--launch-inline",nargs=2)
    modes.add_argument("--full-relay",action="store_true")
    modes.add_argument("--launch-full",nargs=2)
    args=parser.parse_args()
    try:
        if args.full_relay:main(full=True)
        elif args.launch_full:launch(*args.launch_full,full=True)
        elif args.relay or args.guarded_relay:main(args.guarded_relay)
        elif args.launch_inline:launch(*args.launch_inline,guarded=True)
        else:launch(*args.launch)
    except Exception as exc:
        reason=f"MANAGED_GPU_STAGE1_REFUSED:{exc}"
        if args.relay or args.guarded_relay or args.full_relay:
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
