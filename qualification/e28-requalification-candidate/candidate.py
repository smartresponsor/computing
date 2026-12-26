"""Relocatable E28 candidate: no CUDA access on import or CPU/mocked tests.
The archived Python evidence is never imported. Live qualification is separate.
"""
from __future__ import annotations

import ctypes as C
from dataclasses import dataclass
import hashlib
import os
import re
from pathlib import Path
import stat
import struct

MAX_BYTES = 64 * 1024 * 1024
BLOCK = 32
U32 = 1 << 32
LOG_BYTES = 16384
ARTIFACTS = {
    "unpacked": ("gemm_i64_unpacked.ptx", "2d73a9544829b63bd9c69164309ac372d2aae621338605e8c0be6b56eacf2a46"),
    "packed": ("gemm_i64_packed.ptx", "1676e8064ef2e1db6d7fed6e73171b4470d51bc85b013dd8e15a199e3e44e168"),
}
ARCHIVE = Path(__file__).resolve().parent.parent / "e28-experimental"


class QualificationError(RuntimeError):
    """Typed internal failure; no CPU fallback or automatic GPU retry."""


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verified_images(directory: Path = ARCHIVE) -> dict[str, bytes]:
    images = {}
    for key, (name, expected) in ARTIFACTS.items():
        fd = os.open(directory / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as source:
            before = os.fstat(source.fileno())
            if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= 16384:
                raise QualificationError("PTX_FILE_INVALID")
            image = source.read(16385)
            after = os.fstat(source.fileno())
        if (before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
            raise QualificationError("PTX_FILE_DRIFT")
        if len(image) != before.st_size or b"\x00" in image or digest(image) != expected:
            raise QualificationError("PTX_HASH_MISMATCH")
        images[key] = image
    return images


@dataclass(frozen=True)
class Case:
    name: str
    kind: str
    x: tuple[int, ...]
    w: tuple[int, ...]
    b: int
    m: int
    k: int


def case(name, kind, x, w, b, m, k):
    return Case(name, kind, tuple(x), tuple(w), b, m, k)


def validate(value: Case) -> tuple[bytes, bytes, bytes, int]:
    b, m, k = value.b, value.m, value.k
    if any(type(n) is not int or not 0 <= n < U32 for n in (b, m, k)):
        raise QualificationError("SHAPE_BOUND")
    if value.kind not in ("ternary", "pentary"):
        raise QualificationError("UNSUPPORTED_KIND")
    base, group, offset = (3, 5, 1) if value.kind == "ternary" else (5, 3, 2)
    if b*m > U32-BLOCK or k > U32-group:
        raise QualificationError("PTX_INDEX_BOUND")
    if b*k != len(value.x) or m*k != len(value.w):
        raise QualificationError("LENGTH_MISMATCH")
    stride = (k + group-1)//group
    y_bytes = b*m*8
    # Bound aggregate device allocation (unpacked and packed runs each independently).
    if len(value.x) + max(len(value.w), m*stride) + y_bytes > MAX_BYTES:
        raise QualificationError("RESOURCE_LIMIT")
    if any(type(n) is not int or n < -128 or n > 127 for n in value.x):
        raise QualificationError("INVALID_ACTIVATION")
    if any(type(n) is not int or not -offset <= n <= offset for n in value.w):
        raise QualificationError("INVALID_WEIGHT")
    # Unpacked PTX uses 32-bit address multiplication; aggregate cap is stronger.
    if len(value.x) >= U32 or len(value.w) >= U32:
        raise QualificationError("PTX_ADDRESS_BOUND")
    packed = bytes(sum((value.w[row*k+i+j]+offset if i+j < k else offset)*base**j for j in range(group))
                   for row in range(m) for i in range(0,k,group))
    return bytes(n & 255 for n in value.x), bytes(n & 255 for n in value.w), packed, y_bytes


def oracle(value: Case) -> bytes:
    validate(value)
    return b"".join(struct.pack("<q", sum(value.x[i*value.k+j]*value.w[l*value.k+j] for j in range(value.k)))
                    for i in range(value.b) for l in range(value.m))


def sample(state):
    mask = (1 << 64)-1
    state ^= state >> 12
    state ^= (state << 25) & mask
    state ^= state >> 27
    return state, (state*0x2545F4914F6CDD1D) & mask


def fixtures() -> list[Case]:
    # Deterministic inputs reproduce the old packed manifest; no archive import.
    state = 0x853C49E6748FEA9B
    def values(length, alphabet):
        nonlocal state
        out=[]
        for _ in range(length):
            state, n = sample(state)
            out.append(alphabet[n%len(alphabet)])
        return out
    ternary, pentary = (-1,0,1), (-2,-1,0,1,2)
    x = values(7*33,range(-128,128))
    wt, wp = values(5*33,ternary), values(5*33,pentary)
    tx, tw = [10,-20,30,127], [1,-1,0,1,-1,-1,1,0]
    plan = [
        case("ternary_example","ternary",tx,tw,1,2,4),
        case("pentary_extreme","pentary",[-128,127,-1,1],[-2,2,2,-2],1,1,4),
        case("E01_seed_ternary","ternary",x,wt,7,5,33),
        case("E01_seed_pentary","pentary",x,wp,7,5,33),
        case("zero_k","ternary",[],[],2,3,0),
        case("zero_b","ternary",[],[1,0,-1,1,1,1],0,2,3),
        case("zero_m","pentary",[5,6,7],[],1,0,3),
        case("K1_ternary","ternary",range(-128,128),ternary,256,3,1),
        case("K1_pentary","pentary",range(-128,128),pentary,256,5,1),
        case("G6_tail","ternary",[-127,-98,-69,-40,-11,18,47,-110,-81,-52,-23,6,35,64,-93,-64,-35,-6,23,52,81],
             [1,0,-1,1,-1,0,1,0,1,1,-1,0,-1,1,-1,1,0,0,1,-1,-1,1,-1,1,0,-1,1,0,0,-1,-1,1,1,0,-1],3,5,7),
        case("G7_tail","pentary",[-128,127,-64,63,-1,0,1,32,-32,100],
             [2,-2,1,-1,0,2,-2,1,-1,2,-1,1,2,-2,2,0,-1,1,-2,0],1,2,10),
        case("unaligned_k31","ternary",[((i*17)%256)-128 for i in range(2*31)],[ternary[i%3] for i in range(3*31)],2,3,31),
    ]
    for kind, base, group, offset, activations in (
        ("ternary",3,5,1,[1,3,9,27,81,1,1,1,1,1]), ("pentary",5,3,2,[1,5,25,1,1,1])):
        weights = [(code//base**j)%base-offset for code in range(base**group) for j in range(group)]
        plan.append(case(f"exhaustive_{kind}_codes",kind,activations,weights,2,base**group,group))
    state=0x26522026
    for index in range(6):
        state,n=sample(state)
        kind,alphabet=("ternary",ternary) if index%2==0 else ("pentary",pentary)
        b,m,k=1+n%3,1+(n>>8)%4,1+(n>>16)%29
        plan.append(case(f"random_{index}_{kind}",kind,values(b*k,range(-128,128)),values(m*k,alphabet),b,m,k))
    plan.extend([
        case("multibyte_ternary","ternary",[((i*19)%256)-128 for i in range(4*17)],[ternary[i%3] for i in range(8*17)],4,8,17),
        case("multibyte_pentary","pentary",[((i*19)%256)-128 for i in range(4*17)],[pentary[i%5] for i in range(8*17)],4,8,17),
        case("digit_order_lsb","ternary",[4,-3,2,-1,5],[1,-1,0,1,-1],1,1,5),
        case("reuse_first","ternary",tx,tw,1,2,4),
        case("reuse_second","ternary",[-128,127,-5,9],tw,1,2,4),
    ])
    return plan


def normalize_pci(text: str) -> str:
    match=re.fullmatch(r"([0-9a-fA-F]{4}|[0-9a-fA-F]{8}):([0-9a-fA-F]{2}):([0-9a-fA-F]{2})\.([0-7])",text)
    if not match or int(match[1],16)>65535:
        raise QualificationError("INVALID_PCI_PIN")
    return f"{int(match[1],16):04x}:{match[2].lower()}:{match[3].lower()}.{match[4]}"


def checked(rc: int, operation: str):
    if rc:
        raise QualificationError(f"CUDA_{operation}_FAILED_{int(rc)}")


def load_jit(load, image: bytes) -> C.c_void_p:
    """Driver optionValues slots 4 and 6 are immediate numeric capacities.
    Keep the actual log buffers/image alive until the call returns. Never
    return or serialize raw logs, addresses or pointer-valued sizes."""
    image_buffer = C.create_string_buffer(image)
    info, error = C.create_string_buffer(LOG_BYTES), C.create_string_buffer(LOG_BYTES)
    options = (C.c_int*4)(3,4,5,6)
    values = (C.c_void_p*4)(C.cast(info,C.c_void_p), LOG_BYTES, C.cast(error,C.c_void_p), LOG_BYTES)
    module = C.c_void_p()
    checked(load(C.byref(module), C.cast(image_buffer,C.c_void_p), len(options), options, values),"JIT")
    if not module.value:
        raise QualificationError("CUDA_JIT_NULL_HANDLE")
    return module


P = C.c_void_p
U = C.c_uint
D = C.c_uint64
SIZE = C.c_size_t
INT = C.c_int


class Driver:
    """Fresh isolated child only. Bind every operation before creating a
    context. Any GPU/cleanup failure invalidates the run; no relaunch/fallback."""
    signatures = {
        "cuInit":[U],
        "cuCtxGetCurrent":[C.POINTER(P)],
        "cuDeviceGetByPCIBusId":[C.POINTER(INT),C.c_char_p],
        "cuDeviceGetPCIBusId":[P,INT,INT],
        "cuDeviceGetAttribute":[C.POINTER(INT),INT,INT],
        "cuCtxCreate_v2":[C.POINTER(P),U,INT],
        "cuCtxDestroy_v2":[P],
        "cuModuleLoadDataEx":[C.POINTER(P),P,U,C.POINTER(INT),C.POINTER(P)],
        "cuModuleGetFunction":[C.POINTER(P),P,C.c_char_p],
        "cuModuleUnload":[P],
        "cuMemAlloc_v2":[C.POINTER(D),SIZE],
        "cuMemFree_v2":[D],
        "cuMemcpyHtoD_v2":[D,P,SIZE],
        "cuMemcpyDtoH_v2":[P,D,SIZE],
        "cuLaunchKernel":[P,U,U,U,U,U,U,U,P,C.POINTER(P),P],
        "cuCtxSynchronize":[],
    }

    def __init__(self, lib):
        self.f = {}
        for symbol,args in self.signatures.items():
            fn=getattr(lib,symbol)
            fn.argtypes=args
            fn.restype=INT
            self.f[symbol]=fn
        self.context=P()
        self.modules=[]
        self.functions={}
        self.allocations={}
        self.peak=0
        self.launches=0
        self.failed=False
        self.open_started=False
        self.ready=False
        self.ambiguous_frees=set()
        self.context_create_ambiguous=False
        self.closed=False
        self.close_failures=[]

    def call(self, name, *args):
        try:
            checked(self.f[name](*args),name)
        except BaseException:
            self.failed=True
            raise

    def open(self, pci: str, images: dict[str, bytes]):
        if self.open_started or self.closed:
            raise QualificationError("CUDA_SESSION_POISONED")
        self.open_started=True
        self.call("cuInit",0)
        current=P()
        self.call("cuCtxGetCurrent",C.byref(current))
        if current.value is not None:
            raise QualificationError("CUDA_CONTEXT_NOT_ISOLATED")
        device=INT()
        self.call("cuDeviceGetByPCIBusId",C.byref(device),pci.encode("ascii"))
        actual=C.create_string_buffer(32)
        self.call("cuDeviceGetPCIBusId",actual,len(actual),device)
        if normalize_pci(actual.value.decode("ascii"))!=pci:
            raise QualificationError("CUDA_DEVICE_PIN_MISMATCH")
        major,minor=INT(),INT()
        self.call("cuDeviceGetAttribute",C.byref(major),75,device)
        self.call("cuDeviceGetAttribute",C.byref(minor),76,device)
        if (major.value,minor.value)!=(7,5):
            raise QualificationError("CUDA_WRONG_COMPUTE_CAPABILITY")
        created=P()
        try: self.call("cuCtxCreate_v2",C.byref(created),0,device)
        except BaseException:
            self.context_create_ambiguous=True
            raise
        if not created.value:
            self.context_create_ambiguous=True
            raise QualificationError("CUDA_NULL_CONTEXT")
        self.context=created
        for mode,names in (
            ("unpacked",["gemm_i64_unpacked"]),
            ("packed",["gemm_i64_packed_ternary","gemm_i64_packed_pentary"])):
            module=load_jit(self.f["cuModuleLoadDataEx"],images[mode])
            self.modules.append(module)
            for name in names:
                function=P()
                self.call("cuModuleGetFunction",C.byref(function),module,name.encode("ascii"))
                if not function.value:
                    raise QualificationError("CUDA_NULL_FUNCTION")
                self.functions[name]=function
        self.ready=True

    def allocate(self,n):
        if n==0:
            return D(0)
        if n<0 or sum(self.allocations.values())+n>MAX_BYTES:
            raise QualificationError("RESOURCE_LIMIT")
        pointer=D()
        self.call("cuMemAlloc_v2",C.byref(pointer),n)
        if not pointer.value or pointer.value in self.allocations:
            raise QualificationError("CUDA_INVALID_POINTER")
        self.allocations[pointer.value]=n
        self.peak=max(self.peak,sum(self.allocations.values()))
        return pointer

    def upload(self,payload):
        pointer=self.allocate(len(payload))
        if payload:
            buf=C.create_string_buffer(payload,len(payload))
            self.call("cuMemcpyHtoD_v2",pointer,C.cast(buf,P),len(payload))
        return pointer

    def free(self,pointer):
        if pointer.value:
            if pointer.value in self.ambiguous_frees:
                raise QualificationError("CUDA_FREE_ALREADY_UNCONFIRMED")
            try: self.call("cuMemFree_v2",pointer)
            except BaseException:
                self.ambiguous_frees.add(pointer.value)
                raise
            del self.allocations[pointer.value]

    def launch(self,name,x,w,y,value,y_bytes):
        args=(x,w,y,U(value.b),U(value.m),U(value.k))
        params=(P*len(args))(*(C.cast(C.byref(arg),P) for arg in args))
        self.call("cuLaunchKernel",self.functions[name],(value.b*value.m+BLOCK-1)//BLOCK,1,1,BLOCK,1,1,0,None,params,None)
        self.launches+=1
        self.call("cuCtxSynchronize")
        data=C.create_string_buffer(y_bytes)
        self.call("cuMemcpyDtoH_v2",C.cast(data,P),y,y_bytes)
        return data.raw

    def run(self,value: Case) -> dict:
        if self.failed or self.closed or not self.ready or not self.context.value:
            raise QualificationError("CUDA_SESSION_POISONED")
        x,w,packed,y_bytes=validate(value)
        expected=oracle(value)
        if y_bytes==0:
            return {"case":value.name,"output_sha256":digest(expected),"launches":0}
        count=self.launches
        try:
            for name,weights in (("gemm_i64_unpacked",w),("gemm_i64_packed_"+value.kind,packed)):
                xptr,wptr,yptr=self.upload(x),self.upload(weights),self.allocate(y_bytes)
                actual=self.launch(name,xptr,wptr,yptr,value,y_bytes)
                if actual!=expected:
                    raise QualificationError("CUDA_NUMERICAL_MISMATCH")
                for pointer in (yptr,wptr,xptr):
                    self.free(pointer)
        except BaseException:
            self.failed=True
            raise
        return {"case":value.name,"output_sha256":digest(expected),"launches":self.launches-count}

    def close(self):
        # Explicit attempts, then context destruction backstop. Never report
        # success after a failed free/unload/destroy or with live tracked bytes.
        if self.closed:
            return list(self.close_failures)
        self.closed=True
        self.ready=False
        failures=self.close_failures
        if self.context_create_ambiguous:
            failures.append("CUDA_CONTEXT_CREATION_UNCONFIRMED")
        if self.context.value:
            current=P()
            try:
                self.call("cuCtxGetCurrent",C.byref(current))
                if current.value!=self.context.value:
                    failures.append("CUDA_CONTEXT_MISMATCH")
            except BaseException:
                failures.append("CUDA_CONTEXT_QUERY_FAILED")
            if not failures:
                for address in list(reversed(self.allocations)):
                    if address in self.ambiguous_frees:
                        failures.append("CUDA_FREE_UNCONFIRMED")
                        continue
                    try: self.free(D(address))
                    except BaseException: failures.append("CUDA_FREE_FAILED")
                for module in reversed(self.modules):
                    try: self.call("cuModuleUnload",module)
                    except BaseException: failures.append("CUDA_UNLOAD_FAILED")
            self.modules.clear()
            try:
                self.call("cuCtxDestroy_v2",self.context)
                self.context=P()
                current=P()
                self.call("cuCtxGetCurrent",C.byref(current))
                if current.value: failures.append("CUDA_CONTEXT_NOT_CLEARED")
            except BaseException: failures.append("CUDA_CONTEXT_DESTROY_OR_VERIFY_FAILED")
        if self.allocations:
            failures.append("CUDA_FREE_UNCONFIRMED")
        return list(failures)
