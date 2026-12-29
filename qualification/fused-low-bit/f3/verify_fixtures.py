#!/usr/bin/env python3
"""Read-only fixture verification. Does NOT authorize GPU work."""
import copy
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import unittest
from fixtures import validate_manifest

MANIFEST_PIN="77780e9228d2789bef2ae84bc701a630af0114d59d2a397c0823a790534b0b5b"
def need(ok,why):
    if not ok: raise ValueError(why)
def read_fixed(path,cap,expected=None):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
    with os.fdopen(fd,"rb") as f:
        a=os.fstat(f.fileno())
        need(stat.S_ISREG(a.st_mode) and a.st_uid==os.getuid() and a.st_nlink==1 and not a.st_mode&0o022 and 0<a.st_size<=cap,"CUSTODY")
        raw=f.read(cap+1);b=os.fstat(f.fileno())
        need(len(raw)==a.st_size and (a.st_dev,a.st_ino,a.st_size,a.st_ctime_ns)==(b.st_dev,b.st_ino,b.st_size,b.st_ctime_ns),"CHANGED")
        if expected:
            need(len(raw)==expected["bytes"] and hashlib.sha256(raw).hexdigest()==expected["sha256"],"HASH")
        return raw
def verify(root):
    raw=read_fixed(root/"manifest.json",65536)
    need(hashlib.sha256(raw).hexdigest()==MANIFEST_PIN,"MANIFEST_PIN")
    m=json.loads(raw);validate_manifest(m)
    for case in m["cases"]:
        for key,expected in case["payloads"].items():
            read_fixed(root/case["id"]/(key+".bin"),expected["bytes"],expected)
    return m
def negative(m):
    def bad(f):
        x=copy.deepcopy(m);f(x)
        try: validate_manifest(x)
        except (ValueError,KeyError,TypeError):return
        raise AssertionError("negative accepted")
    mutations=[
        lambda x:x.update(live_authorized=True),
        lambda x:x.update(cubin_sha256="1"*64),
        lambda x:x.update(max_launches=97),
        lambda x:x.update(max_pairs=49),
        lambda x:x["cases"][0].update(id="../escape"),
        lambda x:x["cases"][0].update(M=577),
        lambda x:x["cases"][0].update(B=True),
        lambda x:x["cases"][0].update(K=0),
        lambda x:x["cases"][0].update(arm="other"),
        lambda x:x["cases"][0].update(kernel="unbound"),
        lambda x:x["cases"][0].update(device_bytes=0),
        lambda x:x["cases"][0].update(output_count=0),
        lambda x:x["cases"][0]["payloads"]["expected"].update(bytes=1),
        lambda x:x["cases"][0]["payloads"]["expected"].update(sha256="0"*64),
        lambda x:x["cases"][0]["payloads"]["expected"].update(sha256="1"*64),
        lambda x:x["cases"][0]["payloads"]["scale"].update(sha256="1"*64),
        lambda x:x["cases"][0]["payloads"]["x"].update(sha256="1"*64),
        lambda x:x["cases"][0]["payloads"]["weight"].update(sha256="1"*64),
        lambda x:x["schedule"].append(x["schedule"][0]),
        lambda x:x["schedule"][1].update(x["schedule"][0]),
        lambda x:x["schedule"][0].update(round=4),
        lambda x:x["cases"].append(x["cases"][0]),
    ]
    for f in mutations:bad(f)
    # A well-formed but forged manifest still cannot match the compiled-in pin.
    forged=copy.deepcopy(m);forged["schedule"][0],forged["schedule"][1]=forged["schedule"][1],forged["schedule"][0]
    validate_manifest(forged)
    need(hashlib.sha256((json.dumps(forged,indent=2,sort_keys=True)+"\n").encode()).hexdigest()!=MANIFEST_PIN,"FORGED_PIN")
    return len(mutations)+1
if __name__=="__main__":
    need(len(sys.argv)==2,"ROOT")
    m=verify(Path(sys.argv[1]))
    print("F3_REGISTRY_VERIFY_PASS",len(m["cases"])*4,"pinned payloads",negative(m),"negative cases; NOT_AUTHORIZATION")
