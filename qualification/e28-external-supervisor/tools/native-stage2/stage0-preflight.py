#!/usr/bin/env python3
"""Read-only E28 Stage 0 inventory. No CUDA context, compute, privilege or runtime change."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

PCI="00000000:01:00.0"
BOOT=Path("/proc/sys/kernel/random/boot_id")
NVIDIA="/usr/bin/nvidia-smi"
JOURNAL="/usr/bin/journalctl"
MAX_BYTES=2*1024*1024

def need(ok,why):
    if not ok:
        raise RuntimeError(why)

def number(value):
    need(value is not None,"MISSING_SENSOR")
    m=re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)(?: (?:C|W|MiB|%))?",value.strip())
    need(m,"INVALID_SENSOR:"+value)
    return float(m.group(1))

def text_at(node,*paths):
    for path in paths:
        v=node.findtext(path)
        if v and v.strip() not in ("N/A","[N/A]","Not Supported"):
            return v.strip()
    return None

def gpu_snapshot(raw,compute):
    root=ET.fromstring(raw)
    devices=root.findall("gpu")
    need(len(devices)==1,"GPU_COUNT_UNEXPECTED")
    gpu=devices[0]
    identity=text_at(gpu,"pci/pci_bus_id")
    need(identity and identity.lower() in (PCI,"0000:01:00.0"),"PCI_MISMATCH")
    need(compute.strip()=="7.5","COMPUTE_CAPABILITY_MISMATCH")
    name=text_at(gpu,"product_name")
    need(name and "GTX 1650" in name,"GPU_NAME_MISMATCH")
    temp=number(text_at(gpu,"temperature/gpu_temp"))
    utilization=number(text_at(gpu,"utilization/gpu_util"))
    used=number(text_at(gpu,"fb_memory_usage/used"))
    total=number(text_at(gpu,"fb_memory_usage/total"))
    free=number(text_at(gpu,"fb_memory_usage/free"))
    need(total>0 and 0<=free<=total and 0<=used<=total,"VRAM_INVALID")
    power=number(text_at(gpu,"gpu_power_readings/power_draw","power_readings/power_draw","gpu_power_readings/instant_power_draw","gpu_power_readings/average_power_draw"))
    limit=number(text_at(gpu,"gpu_power_readings/current_power_limit","gpu_power_readings/power_limit","power_readings/power_limit"))
    reasons=gpu.find("clocks_event_reasons")
    if reasons is None:
        reasons=gpu.find("clocks_throttle_reasons")
    flags={}
    if reasons is not None:
        for field in reasons:
            flags[field.tag]=field.text
    processes=[]
    for item in gpu.findall("processes/process_info"):
        processes.append(dict(pid=text_at(item,"pid"),type=text_at(item,"type"),
                              name=text_at(item,"process_name"),memory=text_at(item,"used_memory")))
    return dict(pci=identity,name=name,driver=text_at(root,"driver_version"),
                cuda=text_at(root,"cuda_version"),compute_capability=compute.strip(),
                temperature_c=temp,power_w=power,power_limit_w=limit,
                vram_total_mib=total,vram_free_mib=free,vram_used_mib=used,
                utilization_pct=utilization,persistence=text_at(gpu,"persistence_mode"),
                ecc_current=text_at(gpu,"ecc_mode/current_ecc"),throttle_flags=flags,processes=processes)

def run(out,name,args):
    result=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10,check=False,
                          env={"PATH":"/usr/bin:/bin","LC_ALL":"C"})
    need(len(result.stdout)<=MAX_BYTES and len(result.stderr)<=8192,"CAPTURE_LIMIT:"+name)
    (out/(name+".stdout")).write_bytes(result.stdout)
    (out/(name+".stderr")).write_bytes(result.stderr)
    need(result.returncode==0 and not result.stderr,"COMMAND_FAILED:"+name)
    return result.stdout

def collect(out):
    record=dict(schema=1,started=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                gpu_compute_launched=False,live_authorized=False,production_mutation=False,
                issues=[],checks={})
    checks=record["checks"]
    issues=record["issues"]
    def observe(name,fn):
        try:
            checks[name]=fn()
        except Exception as exc:
            issues.append(name+":"+str(exc))
    def system():
        ram=Path("/proc/meminfo").read_text()
        mem=int(re.search(r"^MemAvailable:\s+(\d+) kB$",ram,re.M).group(1))
        return dict(os_release=Path("/etc/os-release").read_text(),uname=" ".join(os.uname()),
                    available_ram_kib=mem,artifact_disk_free_bytes=shutil.disk_usage(out).free,
                    boot_id=BOOT.read_text().strip())
    observe("system",system)
    def ac():
        states={}
        for path in Path("/sys/class/power_supply").glob("*"):
            try:
                if (path/"type").read_text().strip()=="Mains":
                    states[path.name]=(path/"online").read_text().strip()
            except OSError:
                continue
        need(states and any(v=="1" for v in states.values()),"AC_NOT_VERIFIED")
        return states
    observe("ac",ac)
    # These are read-only device inventory calls, not a CUDA workload.
    def gpu():
        raw=run(out,"gpu-xml",[NVIDIA,"-i","0000:01:00.0","-q","-x"])
        cap=run(out,"gpu-compute-cap",[NVIDIA,"-i","0000:01:00.0","--query-gpu=compute_cap","--format=csv,noheader,nounits"])
        return gpu_snapshot(raw,cap.decode())
    observe("gpu",gpu)
    def kernel():
        boot=BOOT.read_text().strip().replace("-","")
        anchor=run(out,"kernel-anchor",[JOURNAL,"--boot=0","--dmesg","--no-pager","-n","1","-o","json"])
        rows=[json.loads(line) for line in anchor.splitlines()]
        need(len(rows)==1 and rows[0].get("_BOOT_ID")==boot and rows[0].get("__CURSOR") and rows[0].get("_TRANSPORT")=="kernel","KERNEL_ANCHOR_UNVERIFIED")
        recent=run(out,"kernel-recent",[JOURNAL,"--boot=0","--dmesg","--since","-10 min","--no-pager","-o","json","--lines=all"])
        flagged=0
        pattern=re.compile(r"\b(xid|nvrm|aer|pcie|acpi)\b|fallen off",re.I)
        for line in recent.splitlines():
            row=json.loads(line)
            need(row.get("_BOOT_ID")==boot and row.get("_TRANSPORT")=="kernel" and row.get("__CURSOR"),"KERNEL_ROW_UNVERIFIED")
            msg=row.get("MESSAGE","")
            need(isinstance(msg,str),"KERNEL_MESSAGE_NOT_TEXT")
            flagged+=int(bool(pattern.search(msg)))
        need(BOOT.read_text().strip().replace("-","")==boot,"BOOT_CHANGED")
        return dict(positive_current_boot_anchor=True,recent_records=len(recent.splitlines()),flagged_records=flagged)
    observe("kernel",kernel)
    if "gpu" in checks:
        g=checks["gpu"]
        if g["driver"]!="620.73.04" or g["cuda"]!="13.5":
            issues.append("GPU_DRIVER_OR_CUDA_DRIFT")
        if g["temperature_c"]>=75 or g["utilization_pct"]!=0:
            issues.append("GPU_NOT_IDLE_OR_THERMAL_MARGIN")
        if g["vram_total_mib"]<4000 or g["vram_free_mib"]<1024:
            issues.append("GPU_VRAM_MARGIN")
        if not g["throttle_flags"] or any(v=="Active" and any(k in name for k in ("power_cap","thermal","power_brake")) for name,v in g["throttle_flags"].items()):
            issues.append("THROTTLE_FLAGS_UNVERIFIED_OR_ACTIVE")
        if any(p["type"]!="G" or Path(p["name"] or "").name not in ("Xorg","Xwayland") for p in g["processes"]):
            issues.append("NON_DISPLAY_GPU_PROCESS_REVIEW")
    if checks.get("kernel",{}).get("flagged_records",0):
        issues.append("RECENT_KERNEL_LINES_NEED_REVIEW")
    record["status"]="STAGE0_CAPTURED_NOT_AUTHORIZATION" if not issues else "STAGE0_BLOCKED_OR_REVIEW"
    record["finished"]=datetime.datetime.now(datetime.timezone.utc).isoformat()
    outpath=out/"preflight.json"
    outpath.write_text(json.dumps(record,indent=2,sort_keys=True)+"\n")
    print(json.dumps(dict(status=record["status"],receipt=str(outpath),
                          sha256=hashlib.sha256(outpath.read_bytes()).hexdigest(),
                          issues=issues,live_authorized=False)))
    return 0 if not issues else 1

def selftest():
    need(number("55.0 C")==55 and number("4096 MiB")==4096,"NUMBER_PARSER")
    for invalid in ("N/A","NaN","-1 C"):
        try:
            number(invalid)
        except RuntimeError:
            continue
        raise RuntimeError("INVALID_SENSOR_ACCEPTED")
    fixture=b"""<nvidia_smi_log><driver_version>620.73.04</driver_version><cuda_version>13.5</cuda_version><gpu><product_name>NVIDIA GeForce GTX 1650</product_name><pci><pci_bus_id>0000:01:00.0</pci_bus_id></pci><temperature><gpu_temp>55 C</gpu_temp></temperature><utilization><gpu_util>0 %</gpu_util></utilization><fb_memory_usage><total>4096 MiB</total><used>6 MiB</used><free>4090 MiB</free></fb_memory_usage><gpu_power_readings><instant_power_draw>11.0 W</instant_power_draw><current_power_limit>35.0 W</current_power_limit></gpu_power_readings><clocks_event_reasons><clocks_event_reason_sw_power_cap>Not Active</clocks_event_reason_sw_power_cap></clocks_event_reasons></gpu></nvidia_smi_log>"""
    need(gpu_snapshot(fixture,"7.5")["power_w"]==11,"GPU_PARSER")
    need(gpu_snapshot(fixture.replace(b"0000:01",b"00000000:01"),"7.5")["temperature_c"]==55,"PCI_VARIANT")
    for bad in (fixture.replace(b"01:00.0",b"02:00.0"),fixture.replace(b"55 C",b"N/A")):
        try:
            gpu_snapshot(bad,"7.5")
        except RuntimeError:
            continue
        raise RuntimeError("INVALID_GPU_FIXTURE_ACCEPTED")
    print("E28_PREFLIGHT_PARSER_SELFTEST_PASS")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--selftest",action="store_true")
    mode.add_argument("--collect",action="store_true")
    args=parser.parse_args()
    if args.selftest:
        selftest()
    else:
        need(os.getuid()==os.geteuid()==1000,"OWNER_REQUIRED")
        os.umask(0o077)
        out=Path(tempfile.mkdtemp(prefix="e28-stage0-",dir=Path(__file__).resolve().parent))
        sys.exit(collect(out))

