#!/usr/bin/env python3
"""Owner-only no-compute persistent sensor feasibility; not live admission."""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import socket
import struct
import subprocess
import sys
import tempfile
import time
import uuid

SELF = Path(__file__).resolve()
TREE_SHA = "da3a9ff472811cd1bf6e1125d9e44f63235790649e66f2bd3c526d4a433a02d2"
NVIDIA = "/usr/bin/nvidia-smi"
ARGS = [NVIDIA, "--id=00000000:01:00.0",
        "--query-gpu=timestamp,pci.bus_id,compute_cap,temperature.gpu,power.draw,memory.used,utilization.gpu,clocks_event_reasons.sw_power_cap,clocks_event_reasons.hw_slowdown,clocks_event_reasons.hw_thermal_slowdown,clocks_event_reasons.hw_power_brake_slowdown,clocks_event_reasons.sw_thermal_slowdown",
        "--format=csv,noheader,nounits", "--loop-ms=100"]
SAMPLES = 30
STARTUP_S = 5
MAX_GAP_S = 0.200
SESSION_S = 12
BOOT = Path("/proc/sys/kernel/random/boot_id")
JOURNAL = "/usr/bin/journalctl"
FLAG = re.compile(r"\b(xid|nvrm|aer|pcie|acpi)\b|fallen off", re.I)

def need(ok, why):
    if not ok:
        raise RuntimeError(why)

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def parse(raw):
    need(len(raw) <= 160, "SAMPLE_TOO_LONG")
    fields = [x.strip() for x in raw.decode("ascii").split(",")]
    need(len(fields) == 4, "SAMPLE_FIELDS")
    ts = dt.datetime.strptime(fields[0], "%Y/%m/%d %H:%M:%S.%f").replace(tzinfo=dt.timezone.utc)
    need(fields[1].lower() in ("00000000:01:00.0", "0000:01:00.0") and fields[2] == "7.5", "SAMPLE_IDENTITY")
    need(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", fields[3]), "TEMP_FORMAT")
    temp = float(fields[3])
    need(0 <= temp < 75, "TEMP_LIMIT")
    return ts.timestamp(), temp

def read_line(peer, deadline):
    # Never accept queued multiple complete lines as fresh samples.
    data = bytearray()
    while True:
        left = deadline - time.monotonic()
        need(left > 0, "SENSOR_SAMPLE_DEADLINE")
        peer.settimeout(left)
        try:
            buf = peer.recv(161 - len(data))
        except TimeoutError:
            raise RuntimeError("SENSOR_SAMPLE_DEADLINE") from None
        observed = time.monotonic()
        need(observed < deadline and buf, "SENSOR_EOF_OR_DEADLINE")
        data.extend(buf)
        need(len(data) <= 160, "SENSOR_LINE_LIMIT")
        if b"\n" in data:
            need(data.endswith(b"\n") and data.count(b"\n") == 1, "SENSOR_BUFFERED_BATCH")
            return bytes(data[:-1]), observed

def journal(boot, cursor=None):
    args = [JOURNAL, "--system", "--dmesg", "--no-pager", "-o", "json", "--boot="+boot]
    args += ["--lines=1"] if cursor is None else ["--lines=all", "--cursor="+cursor]
    r = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=3,
                       env={"PATH":"/usr/bin:/bin","LC_ALL":"C"}, check=False)
    need(r.returncode == 0 and not r.stderr and len(r.stdout)<262144, "JOURNAL_READ_FAILED")
    rows=[json.loads(x) for x in r.stdout.splitlines()]
    need(0<len(rows)<=1000, "JOURNAL_POSITIVE_ANCHOR_MISSING")
    for row in rows:
        need(row.get("_BOOT_ID")==boot and row.get("_TRANSPORT")=="kernel" and
             isinstance(row.get("MESSAGE"),str) and isinstance(row.get("__CURSOR"),str) and
             isinstance(row.get("__MONOTONIC_TIMESTAMP"),str), "JOURNAL_RECORD_INVALID")
    return rows, r.stdout

def row_identity(r):
    return tuple(r[k] for k in ("_BOOT_ID","_TRANSPORT","__CURSOR","__MONOTONIC_TIMESTAMP","MESSAGE"))

def fixture(address):
    need(os.getuid()==os.geteuid()==1000, "OWNER_REQUIRED")
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as peer:
        peer.connect(address)
        peer.settimeout(5)
        data=b""
        while len(data)<6:
            buf=peer.recv(6-len(data))
            need(buf,"NO_SENSOR_START")
            data+=buf
        need(data==b"START\n","BAD_SENSOR_START")
        os.dup2(peer.fileno(),1)
        os.dup2(peer.fileno(),2)
        peer.close()
        os.execve(NVIDIA,ARGS,{"PATH":"/usr/bin:/bin","LC_ALL":"C","TZ":"UTC","CUDA_VISIBLE_DEVICES":""})

def collect():
    need(os.getuid()==os.geteuid()==1000,"OWNER_REQUIRED")
    os.umask(0o077)
    out=Path(tempfile.mkdtemp(prefix="sensor-receipt-",dir=SELF.parent))
    receipt=dict(schema=1,live_authorized=False,gpu_compute_launched=False,production_mutation=False,
                 samples=[],status="E28_SENSOR_STREAM_BLOCKED",errors=[],cleanup_verified=False)
    tree=SELF.with_name("qualify-process-tree.py")
    need(sha(tree)==TREE_SHA,"TREE_HELPER_MISMATCH")
    h=runpy.run_path(str(tree),run_name="e28_tree_helpers")
    unit="e28-sensor-"+uuid.uuid4().hex+".service"
    receipt["unit"]=unit
    invocation=None
    group=None
    inode=None
    members=[]
    start=time.monotonic()
    boot=BOOT.read_text().strip().replace("-","")
    try:
        # Owner recovery inventory before any driver access.
        ps=h["cmd"](["/usr/bin/ps","-eo","pid,stat,comm"]).stdout.splitlines()
        need(not any(len(line.split())==3 and line.split()[-1]=="nvidia-smi" for line in ps[1:]),
             "EXISTING_NVIDIA_SMI_PROCESS")
        anchor,raw=journal(boot)
        need(len(anchor)==1,"JOURNAL_ANCHOR_COUNT")
        (out/"kernel-anchor.jsonl").write_bytes(raw)
        need(h["show"](unit).get("LoadState")=="not-found","UNIT_COLLISION")
        with tempfile.TemporaryDirectory(prefix="e28-sensor-sock-") as sd:
            address=str(Path(sd)/"peer.sock")
            with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as listener:
                listener.bind(address);listener.listen(1);listener.settimeout(4)
                h["cmd"]([h["SYSTEMD_RUN"],"--user","--quiet",f"--unit={unit}","--service-type=exec",
                          "--property=KillMode=control-group","--property=SendSIGKILL=yes",
                          "--property=Delegate=no","--property=Restart=no",
                          "--property=RuntimeMaxSec=15s","--property=TimeoutStopSec=1s",
                          "--property=TasksMax=8","--property=NoNewPrivileges=yes",
                          "--property=StandardOutput=null","--property=StandardError=null",
                          "--",sys.executable,"-I","-B",str(SELF),"--fixture",address])
                initial=h["show"](unit)
                invocation=initial.get("InvocationID")
                h["fixed_contract"](initial,unit)
                receipt["initial"]=initial
                peer,_=listener.accept()
                with peer:
                    pid,uid,_=struct.unpack("3i",peer.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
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
                    sent=time.monotonic()
                    peer.settimeout(1);peer.sendall(b"START\n")
                    expiry=sent+SESSION_S
                    first_temp=None
                    previous=None
                    for index in range(SAMPLES):
                        deadline=min(expiry, sent+STARTUP_S if previous is None else previous[0]+MAX_GAP_S)
                        raw,observed=read_line(peer,deadline)
                        (out/f"sample-{index:02d}.raw").write_bytes(raw+b"\n")
                        ts,temp=parse(raw)
                        need(abs(time.time()-ts)<1,"SENSOR_WALL_TIME_STALE")
                        if first_temp is None:
                            first_temp=temp
                            receipt["startup_ms"]=(observed-sent)*1000
                        else:
                            need(temp-first_temp<10,"THERMAL_RISE")
                            need(0<ts-previous[1]<=MAX_GAP_S,"SENSOR_TIMESTAMP_GAP")
                        receipt["samples"].append(dict(index=index,elapsed_ms=(observed-sent)*1000,
                               timestamp=ts,temperature_c=temp,gap_ms=None if previous is None else (observed-previous[0])*1000))
                        previous=(observed,ts)
                    need(len(receipt["samples"])==SAMPLES,"SAMPLE_COUNT")
                    need(h["proc"](pid)["start_ticks"]==member["start_ticks"],"SENSOR_PID_CHANGED")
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
                end=h["show"](unit)
                receipt["final"]=end
                if end.get("InvocationID")==invocation and end.get("ActiveState")=="failed":
                    h["cmd"]([h["SYSTEMCTL"],"--user","reset-failed","--",unit])
            except Exception as exc:
                receipt["errors"].append("CLEANUP:"+str(exc))
        try:
            need(BOOT.read_text().strip().replace("-","")==boot,"BOOT_CHANGED")
            if "anchor" in locals():
                rows,raw=journal(boot,anchor[0]["__CURSOR"])
                (out/"kernel-delta.jsonl").write_bytes(raw)
                need(row_identity(rows[0])==row_identity(anchor[0]),"JOURNAL_ANCHOR_LOST")
                seen=set()
                last=0
                for row in rows:
                    cursor=row["__CURSOR"];tm=int(row["__MONOTONIC_TIMESTAMP"])
                    need(cursor not in seen and tm>=last,"JOURNAL_CONTINUITY")
                    seen.add(cursor);last=tm
                need(not any(FLAG.search(row["MESSAGE"]) for row in rows[1:]),"KERNEL_EVENT_STOP")
                receipt["journal_continuity"]=True
        except Exception as exc:
            receipt["errors"].append(str(exc))
    if not receipt["errors"] and receipt["cleanup_verified"] and receipt.get("journal_continuity") and len(receipt["samples"])==SAMPLES:
        receipt["status"]="E28_SENSOR_STREAM_PASS_NO_COMPUTE"
    receipt["elapsed_ms"]=(time.monotonic()-start)*1000
    receipt["raw_sha256"]={p.name:sha(p) for p in sorted(out.iterdir()) if p.is_file()}
    p=out/"receipt.json"
    p.write_text(json.dumps(receipt,indent=2,sort_keys=True)+"\n")
    print(json.dumps(dict(status=receipt["status"],receipt=str(p),sha256=sha(p),
                 samples=len(receipt["samples"]),startup_ms=receipt.get("startup_ms"),
                 max_gap_ms=max((s["gap_ms"] or 0 for s in receipt["samples"]),default=0),
                 cleanup_verified=receipt["cleanup_verified"],errors=receipt["errors"],live_authorized=False)))
    return 0 if receipt["status"].endswith("PASS_NO_COMPUTE") else 1

def selftest():
    good=b"2026/12/26 23:00:00.123, 00000000:01:00.0, 7.5, 59"
    need(parse(good)[1]==59,"PARSE")
    for bad in (good.replace(b"59",b"75"),good.replace(b"7.5",b"8.0"),good.replace(b"59",b"N/A")):
        try:parse(bad)
        except (RuntimeError,ValueError):continue
        raise RuntimeError("INVALID_SAMPLE_ACCEPTED")
    print("E28_SENSOR_STREAM_SELFTEST_PASS")

if __name__ == "__main__":
    args = sys.argv[1:]
    need(len(args)==2 and args[0]=="--fixture","FIXED_SENSOR_FIXTURE_REQUIRED")
    fixture(args[1])
