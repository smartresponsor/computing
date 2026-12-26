#!/usr/bin/env python3
"""Offline-first E28 candidate supervisor. Never run live without separate GO."""
from __future__ import annotations

import argparse
import ctypes
import json
import math
import multiprocessing
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from candidate import (ARTIFACTS, ARCHIVE, MAX_BYTES, Driver, QualificationError, digest,
                       fixtures, normalize_pci, oracle, validate, verified_images)

# Source gate intentionally remains closed. Enabling it requires a separately
# reviewed owner-approved change after host supervisor and telemetry qualification.
LIVE_QUALIFICATION_ENABLED = False
OWNER_ACK = "E28_GPU_REQUALIFICATION_APPROVED"
MAX_TOTAL = 60.0
MAX_CASE = 5.0
MAX_TEMP = 75.0
MAX_RISE = 10.0
UNSAFE = re.compile(r"\b(?:Xid|NVRM|AER|PCIe|ACPI)\b|fallen off", re.I)
RECEIPT_HASH = "9580c2c2d1cdce8a186b1c1e5fbbe9d8e43bebbd1c655754e9db4350f97bc1f7"


def cpu_only():
    verified_images()
    data=(ARCHIVE/"gpu-packed.json").read_bytes()
    if digest(data)!=RECEIPT_HASH:
        raise QualificationError("ARCHIVE_MANIFEST_HASH_MISMATCH")
    historical=json.loads(data)["cases"]
    plan=fixtures()
    if len(historical)!=len(plan):
        raise QualificationError("FIXTURE_COUNT_MISMATCH")
    for value,old in zip(plan,historical,strict=True):
        x,w,packed,_=validate(value)
        exact=(value.name,value.kind,value.b,value.m,value.k,digest(x),digest(w),digest(packed),digest(oracle(value)))
        recorded=(old["name"],old["kind"],old["B"],old["M"],old["K"],old["x_sha256"],old["w_sha256"],old["packed_sha256"],old["cpu_y_sha256"])
        if exact!=recorded:
            raise QualificationError("CPU_FIXTURE_HASH_MISMATCH")
    return {"status":"CPU_FIXTURE_PASS","cases":len(plan),"gpu_launched":False,"production_ready":False}


def bounded_command(argv: list[str], deadline: float) -> str:
    remaining=deadline-time.monotonic()
    if remaining<=0:
        raise QualificationError("SUPERVISOR_DEADLINE")
    try:
        result=subprocess.run(argv,stdin=subprocess.DEVNULL,capture_output=True,timeout=min(2.0,remaining),
                              env={**os.environ,"LC_ALL":"C"})
    except (OSError,subprocess.SubprocessError):
        raise QualificationError("TELEMETRY_UNAVAILABLE") from None
    if result.returncode!=0 or result.stderr.strip() or len(result.stdout)>256*1024:
        raise QualificationError("TELEMETRY_UNAVAILABLE")
    try:
        return result.stdout.decode("utf-8",errors="strict")
    except UnicodeError:
        raise QualificationError("TELEMETRY_UNAVAILABLE") from None


class Telemetry:
    """Actual host queries are called only in explicitly opted-in GPU mode.
    No raw journal/log content is retained in receipts."""
    def __init__(self,pci: str):
        self.pci=pci
        self.since=int(time.time())
        self.initial=None
        self.samples=[]
        self.boot_id=None
    def boot_access(self,deadline):
        # A successful empty read is not a kernel-log access witness. Require
        # one actual current-boot kernel record and a matching native boot ID.
        try:
            native=Path("/proc/sys/kernel/random/boot_id").read_text().strip().replace("-","")
            output=bounded_command(["/usr/bin/journalctl","-k","-b","--lines=1",
                                    "--no-pager","--output=json"],deadline)
            rows=output.strip().splitlines()
            if len(rows)!=1:
                raise ValueError
            record=json.loads(rows[0])
            if (not re.fullmatch(r"[0-9a-f]{32}",native) or record.get("_TRANSPORT")!="kernel" or
                    record.get("_BOOT_ID")!=native or not isinstance(record.get("__CURSOR"),str) or not record["__CURSOR"] or
                    (self.boot_id is not None and self.boot_id!=native)):
                raise ValueError
            self.boot_id=native
        except (OSError,ValueError,TypeError,AttributeError):
            raise QualificationError("KERNEL_JOURNAL_ACCESS_UNVERIFIED") from None
    def check(self,deadline):
        self.boot_access(deadline)
        csv=bounded_command(["/usr/bin/nvidia-smi","-i",self.pci,
                             "--query-gpu=pci.bus_id,compute_cap,temperature.gpu","--format=csv,noheader,nounits"],deadline)
        rows=csv.strip().splitlines()
        try:
            if len(rows)!=1:
                raise ValueError
            bus,cc,temp=map(str.strip,rows[0].split(","))
            temperature=float(temp)
            if normalize_pci(bus)!=self.pci or cc!="7.5" or not math.isfinite(temperature) or temperature<0:
                raise ValueError
        except (ValueError,QualificationError):
            raise QualificationError("TELEMETRY_IDENTITY_UNVERIFIED") from None
        if self.initial is None:
            self.initial=temperature
        self.samples.append(temperature)
        if temperature>=MAX_TEMP or temperature-self.initial>=MAX_RISE:
            raise QualificationError("THERMAL_STOP")
        logs=bounded_command(["/usr/bin/journalctl","-k","--since",f"@{self.since}",
                              "--lines=1001","--no-pager","--output=cat"],deadline)
        if len(logs.splitlines())>=1001:
            raise QualificationError("JOURNAL_TRUNCATION_UNVERIFIED")
        if UNSAFE.search(logs):
            raise QualificationError("HOST_KERNEL_EVENT_STOP")


def worker(conn,pci,images,value):
    """Internal multiprocessing target, not a public CLI entry point.
    Its context belongs exclusively to this fresh process. No retry."""
    driver=None
    result=None
    status="CUDA_WORKER_FAILED"
    failures=[]
    try:
        if not LIVE_QUALIFICATION_ENABLED:
            raise QualificationError("E28_LIVE_SOURCE_HOLD")
        if any(digest(images[mode])!=item[1] for mode,item in ARTIFACTS.items()):
            raise QualificationError("PTX_HASH_MISMATCH")
        driver=Driver(ctypes.CDLL("libcuda.so.1"))
        driver.open(pci,images)
        conn.send(("ready",))
        if not conn.poll(MAX_CASE) or conn.recv()!=("launch",):
            raise QualificationError("SUPERVISOR_LAUNCH_NOT_GRANTED")
        result=driver.run(value)
        status="CANDIDATE_NUMERICAL_PASS_NOT_QUALIFIED"
    except QualificationError as error:
        status=str(error)
    except BaseException:
        status="CUDA_WORKER_FAILED"
    finally:
        if driver is not None:
            try: failures=driver.close()
            except BaseException: failures=["CUDA_CLOSE_UNCONFIRMED"]
        if failures:
            status="CUDA_CLEANUP_FAILED"
        try:
            conn.send(("result",{"status":status,"case":result,"cleanup_errors":failures,
                                 "peak_device_bytes":driver.peak if driver is not None else None,
                                 "live_device_bytes_after_close":sum(driver.allocations.values()) if driver is not None else None,
                                 "launches":driver.launches if driver is not None else None}))
        except (OSError,EOFError):
            pass
        conn.close()


def wait_message(conn,process,deadline,telemetry,clock=time.monotonic):
    """An actual external process deadline, not a cuda sync timeout."""
    next_check=clock()+1.0
    while True:
        now=clock()
        if now>=deadline:
            raise QualificationError("SUPERVISOR_DEADLINE")
        if conn.poll(min(0.1,deadline-now)):
            if clock()>=deadline:
                raise QualificationError("SUPERVISOR_DEADLINE")
            try:
                return conn.recv()
            except (EOFError,OSError):
                raise QualificationError("WORKER_RECEIPT_UNAVAILABLE") from None
        if not process.is_alive():
            raise QualificationError("WORKER_RECEIPT_UNAVAILABLE")
        if clock()>=next_check:
            telemetry.check(deadline)
            next_check=clock()+1.0


def stop_worker(process):
    """Best-effort bounded termination; a driver hang may outlive its client.
    Return false if the OS process cannot be reaped, never treat as recovery."""
    try:
        if process.is_alive():
            process.terminate()
            process.join(1)
        if process.is_alive():
            process.kill()
            process.join(1)
        if not process.is_alive():
            process.join(0)
            return True
    except (OSError,ValueError,AssertionError):
        pass
    return False


def supervise(pci,images,value):
    deadline=time.monotonic()+MAX_TOTAL
    telemetry=Telemetry(pci)
    process=None
    parent=child=None
    result={"status":"NOT_STARTED","worker_started":False,"launch_permission_issued":False,"requires_owner_recovery":False}
    try:
        if not LIVE_QUALIFICATION_ENABLED:
            raise QualificationError("E28_LIVE_SOURCE_HOLD")
        # Validate expected data and telemetry before starting a CUDA process.
        expected=digest(oracle(value))
        telemetry.check(deadline)
        context=multiprocessing.get_context("spawn")
        parent,child=context.Pipe(duplex=True)
        process=context.Process(target=worker,args=(child,pci,images,value),daemon=True)
        process.start()
        result["worker_started"]=True
        child.close();child=None
        ready=wait_message(parent,process,deadline,telemetry)
        if isinstance(ready,tuple) and len(ready)==2 and ready[0]=="result":
            result["worker_receipt"]=ready[1]
            raise QualificationError("CUDA_WORKER_NOT_READY")
        if ready!=("ready",):
            raise QualificationError("WORKER_PROTOCOL_INVALID")
        telemetry.check(deadline)
        case_deadline=min(deadline,time.monotonic()+MAX_CASE)
        parent.send(("launch",))
        result["launch_permission_issued"]=True
        final=wait_message(parent,process,case_deadline,telemetry)
        if not isinstance(final,tuple) or len(final)!=2 or final[0]!="result" or not isinstance(final[1],dict):
            raise QualificationError("WORKER_PROTOCOL_INVALID")
        receipt=final[1]
        result["worker_receipt"]=receipt
        expected_launches=2 if value.b*value.m else 0
        peak=receipt.get("peak_device_bytes")
        if (set(receipt)!={"status","case","cleanup_errors","peak_device_bytes","live_device_bytes_after_close","launches"} or
            receipt.get("status")!="CANDIDATE_NUMERICAL_PASS_NOT_QUALIFIED" or receipt.get("cleanup_errors")!=[] or
            type(peak) is not int or not 0<=peak<=MAX_BYTES or
            type(receipt.get("live_device_bytes_after_close")) is not int or receipt["live_device_bytes_after_close"]!=0 or
            type(receipt.get("launches")) is not int or receipt["launches"]!=expected_launches or
            receipt.get("case")!={"case":value.name,"output_sha256":expected,"launches":expected_launches}):
            raise QualificationError("CUDA_WORKER_RESULT_UNVERIFIED")
        process.join(max(0,min(case_deadline-time.monotonic(),1.0)))
        if process.is_alive() or process.exitcode!=0 or time.monotonic()>=case_deadline:
            raise QualificationError("WORKER_EXIT_UNVERIFIED")
        telemetry.check(deadline)
        result["status"]="CANDIDATE_NUMERICAL_PASS_NOT_QUALIFIED"
    except QualificationError as error:
        result["status"]=str(error)
    except BaseException:
        result["status"]="SUPERVISOR_FAILURE"
    finally:
        if process is not None and result["worker_started"]:
            result["worker_reaped"]=stop_worker(process)
            if not result["worker_reaped"] or result["status"]!="CANDIDATE_NUMERICAL_PASS_NOT_QUALIFIED":
                result["requires_owner_recovery"]=True
        if parent is not None: parent.close()
        if child is not None: child.close()
    result["temperature_samples_c"]=telemetry.samples
    result["production_ready"]=False
    result["speedup_claim"]=False
    result["automatic_retry_allowed"]=False
    return result


def fresh_output(root: Path) -> Path:
    root=root.absolute()
    if root.resolve(strict=True)!=root or not root.is_dir():
        raise QualificationError("OUTPUT_ROOT_UNSAFE")
    info=root.stat()
    if info.st_uid!=os.getuid() or info.st_mode&0o077:
        raise QualificationError("OUTPUT_ROOT_NOT_OWNER_PRIVATE")
    if root==ARCHIVE.parents[1] or ARCHIVE.parents[1] in root.parents or any(
            part.startswith("e28-scratch-") or part.startswith("e28-published-") for part in root.parts):
        raise QualificationError("HISTORICAL_OR_REPOSITORY_OUTPUT_DENIED")
    return Path(tempfile.mkdtemp(prefix="e28-candidate-",dir=root))


def write_receipt(out: Path,receipt):
    fd=os.open(out/"receipt.json",os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w") as dst:
        json.dump(receipt,dst,indent=2,sort_keys=True)
        dst.write("\n")
        dst.flush()
        os.fsync(dst.fileno())


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument("--cpu-only",action="store_true")
    modes.add_argument("--gpu",action="store_true")
    parser.add_argument("--owner-go")
    parser.add_argument("--pci")
    parser.add_argument("--case")
    parser.add_argument("--output-root",type=Path)
    args=parser.parse_args(argv)
    if args.cpu_only and not any((args.owner_go,args.pci,args.case,args.output_root)):
        print(json.dumps(cpu_only(),sort_keys=True))
        return 0
    if not (args.gpu and args.owner_go==OWNER_ACK and args.pci and args.case and args.output_root):
        print("E28_HOLD_OWNER_GO: no GPU access")
        return 78
    if not LIVE_QUALIFICATION_ENABLED:
        print("E28_LIVE_SOURCE_HOLD: separate owner-approved qualification required; no GPU access")
        return 78
    if sys.platform!="linux" or any(os.environ.get(k) for k in ("LD_PRELOAD","LD_LIBRARY_PATH","CUDA_VISIBLE_DEVICES")):
        print("E28_ENVIRONMENT_UNQUALIFIED: no GPU access")
        return 78
    try:
        pci=normalize_pci(args.pci)
        value=next((c for c in fixtures() if c.name==args.case),None)
        if value is None:
            raise QualificationError("FIXTURE_NOT_ADMITTED")
        images=verified_images()
        validate(value)
        output=fresh_output(args.output_root)
        result=supervise(pci,images,value)
        result.update({"fixture":value.name,"ptx_sha256":{mode:item[1] for mode,item in ARTIFACTS.items()},
                       "max_total_seconds":MAX_TOTAL,"max_case_seconds":MAX_CASE,"authorization_acknowledged":True,
                       "not_a_runtime_or_release_approval":True})
        try: write_receipt(output,result)
        except OSError:
            print("E28_RECEIPT_WRITE_FAILED: owner recovery required if worker started; no automatic retry")
            return 1
        print(json.dumps({"status":result["status"],"receipt":str(output/"receipt.json")}))
        return 0 if result["status"]=="CANDIDATE_NUMERICAL_PASS_NOT_QUALIFIED" else 1
    except (OSError,QualificationError):
        print("E28_CANDIDATE_PREFLIGHT_OR_OUTPUT_FAILED: no automatic retry")
        return 1


if __name__=="__main__":
    sys.exit(main())
