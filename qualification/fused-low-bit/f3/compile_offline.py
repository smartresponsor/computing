#!/usr/bin/env python3
"""Qualification-only offline NVIDIA compilation; no driver API or launch."""
import ctypes as C
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

ROOT=Path("/usr/local/lib/ollama/mlx_cuda_v13")
PINS={
 "libnvrtc.so.13.0.88":"a49e67e8e74590f1e98de55c39c6287efd3f59e3c3797464d7bbe0fe01349b11",
 "libnvrtc-builtins.so.13.0.88":"91dcd944d01da9c0f08fff5d779db136a47f6d62bdb63bae900d2f481e92c3a2",
}
def need(ok,why):
    if not ok: raise RuntimeError(why)
def digest(p):
    return hashlib.file_digest(p.open("rb"),"sha256").hexdigest()
def no_driver():
    maps=Path("/proc/self/maps").read_text()
    need("libcuda.so" not in maps and "libcudart.so" not in maps,"DRIVER_OR_RUNTIME_MAPPED")
def main():
    need(len(sys.argv)==2,"OUTPUT_DIRECTORY_REQUIRED")
    out=Path(sys.argv[1]);need(out.is_dir(),"OUTPUT_DIRECTORY_MISSING")
    for p in [ROOT,*ROOT.parents]:
        a=p.stat();need(a.st_uid==0 and not a.st_mode&0o022,"UNTRUSTED_TOOL_PARENT")
    for name,h in PINS.items():
        p=ROOT/name;a=p.lstat()
        need(stat.S_ISREG(a.st_mode) and a.st_uid==0 and not a.st_mode&0o022 and digest(p)==h,"TOOL_PIN:"+name)
    need((ROOT/"libnvrtc-builtins.so.13.0").resolve()==ROOT/"libnvrtc-builtins.so.13.0.88","BUILTINS_LINK")
    need(os.environ.get("CUDA_VISIBLE_DEVICES")=="-1" and os.environ.get("CUDA_CACHE_DISABLE")=="1" and os.environ.get("LD_LIBRARY_PATH")==str(ROOT),"OFFLINE_ENV_REQUIRED")
    no_driver()
    lib=C.CDLL(str(ROOT/"libnvrtc.so.13.0.88"))
    def api(name,types):
        f=getattr(lib,name);f.argtypes=types;f.restype=C.c_int;return f
    PI=C.POINTER(C.c_int);PZ=C.POINTER(C.c_size_t);PP=C.POINTER(C.c_void_p);PS=C.POINTER(C.c_char_p)
    version=api("nvrtcVersion",[PI,PI]);narch=api("nvrtcGetNumSupportedArchs",[PI]);archs=api("nvrtcGetSupportedArchs",[PI])
    create=api("nvrtcCreateProgram",[PP,C.c_char_p,C.c_char_p,C.c_int,PS,PS])
    compile_=api("nvrtcCompileProgram",[C.c_void_p,C.c_int,PS])
    logsize=api("nvrtcGetProgramLogSize",[C.c_void_p,PZ]);getlog=api("nvrtcGetProgramLog",[C.c_void_p,C.c_void_p])
    size=api("nvrtcGetCUBINSize",[C.c_void_p,PZ]);get=api("nvrtcGetCUBIN",[C.c_void_p,C.c_void_p]);destroy=api("nvrtcDestroyProgram",[PP])
    major,minor,n=C.c_int(),C.c_int(),C.c_int()
    need(version(C.byref(major),C.byref(minor))==0 and narch(C.byref(n))==0 and 1<=n.value<=64,"VERSION_ARCHS")
    arch=(C.c_int*n.value)();need(archs(arch)==0 and 75 in arch and (major.value,minor.value)==(13,0),"SM75_UNSUPPORTED")
    base=Path(__file__).resolve().parent
    source=(base/"kernel.cu").read_bytes();header=(base/"layout.h").read_bytes()
    opts=[b"--gpu-architecture=sm_75",b"--std=c++17",b"-no-cache"]
    result={"nvrtc":[major.value,minor.value],"archs":list(arch),"options":[x.decode() for x in opts],"pins":PINS,"inputs":{name:digest(base/name) for name in ["kernel.cu","layout.h","compile_offline.py"]},"outputs":[]}
    for i in range(2):
        p=C.c_void_p()
        need(create(C.byref(p),source,b"kernel.cu",1,(C.c_char_p*1)(header),(C.c_char_p*1)(b"layout.h"))==0,"PROGRAM")
        try:
            rc=compile_(p,len(opts),(C.c_char_p*len(opts))(*opts))
            z=C.c_size_t();need(logsize(p,C.byref(z))==0 and z.value<=1048576,"LOGSIZE")
            buf=C.create_string_buffer(z.value);need(getlog(p,buf)==0,"LOG")
            (out/f"compile-{i}.log").write_bytes(buf.value)
            need(rc==0, f"NVRTC_COMPILE_{rc}: "+buf.value.decode(errors="replace"))
            need(size(p,C.byref(z))==0 and 64<=z.value<=4194304,"CUBIN_SIZE")
            cubin=C.create_string_buffer(z.value);need(get(p,cubin)==0 and cubin.raw[:4]==b"\x7fELF","CUBIN")
            dest=out/f"f3-sm75-{i}.cubin";dest.write_bytes(cubin.raw)
            result["outputs"].append({"bytes":z.value,"sha256":digest(dest),"log_sha256":digest(out/f"compile-{i}.log")})
        finally:
            need(destroy(C.byref(p))==0,"DESTROY")
        no_driver()
    result["reproducible"]=result["outputs"][0]["sha256"]==result["outputs"][1]["sha256"]
    result["driver_runtime_mapped"]=False
    (out/"compile-receipt.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))
    print("F3_NVRTC_SM75_OFFLINE_PASS_NO_DRIVER_MAPPING_NO_GPU")
if __name__=="__main__":main()
