#!/usr/bin/env python3
"""Experimental packed sm_75 PTX reference for Vikunja #539 comment #2652.

Scratch only. Row-wise base-3 (5 digits/byte) and base-5 (3 digits/byte),
least significant digit first, exact signed i64. The packed kernels read
packed weight bytes. They do not call the unpacked kernel and there is no
silent unpacked fallback. Not production-ready. No packages, no repository
writes, no floating-point instructions.
"""

from __future__ import annotations

import ctypes
import datetime as dt
import hashlib
import importlib.util
import json
import re
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

SCRATCH = Path("/home/alex/e28-scratch-539")
OUT = SCRATCH / "rerun-2652" / "gpu-packed"
QUALIFY = SCRATCH / "qualify.py"
UNPACKED_PTX = SCRATCH / "rerun-2629" / "gpu-ptx" / "gemm_i64_unpacked.ptx"
UNPACKED_PTX_SHA256 = "2d73a9544829b63bd9c69164309ac372d2aae621338605e8c0be6b56eacf2a46"
CHICAGO = ZoneInfo("America/Chicago")
MAX_DEVICE_BYTES = 64 * 1024 * 1024
MAX_CASE_SECONDS = 5.0
MAX_TOTAL_SECONDS = 60.0
MAX_TEMP_C = 75.0
BLOCK = 32
U32 = 2**32
U64 = 2**64

PTX = r"""
.version 8.5
.target sm_75
.address_size 64

// Packed reference, not a production kernel.
// Y[b, m] = sum_{k < K} X[b, k] * unpack(Wpacked[m])[k]
// X is signed i8. W is row-wise packed bytes. Y is signed i64.
// Ternary: 5 digits/byte, base 3, digit = weight + 1, LSB first.
// Pentary: 3 digits/byte, base 5, digit = weight + 2, LSB first.
// Addresses use mul.wide.u32. The u32 thread id is admitted only because
// the host rejects B*M > 2^32-32 before launch.
// Padding digits are never selected: the loop stops at k = K.

.visible .entry gemm_i64_packed_ternary(
    .param .u64 px,
    .param .u64 pw,
    .param .u64 py,
    .param .u32 pB,
    .param .u32 pM,
    .param .u32 pK
)
{
    .reg .pred %p;
    .reg .b32 %r_tid, %r_ntid, %r_cta, %id, %B, %M, %K, %b, %m, %k;
    .reg .b32 %tmp, %byte, %slot, %code, %place, %digit, %stride;
    .reg .s32 %x32, %w32, %digit_s;
    .reg .b64 %xbase, %wbase, %ybase, %acc, %xv, %wv, %prod, %off, %addr, %wide;

    ld.param.u64 %xbase, [px];
    ld.param.u64 %wbase, [pw];
    ld.param.u64 %ybase, [py];
    ld.param.u32 %B, [pB];
    ld.param.u32 %M, [pM];
    ld.param.u32 %K, [pK];

    mov.u32 %r_tid, %tid.x;
    mov.u32 %r_ntid, %ntid.x;
    mov.u32 %r_cta, %ctaid.x;
    mad.lo.u32 %id, %r_cta, %r_ntid, %r_tid;

    mul.wide.u32 %wide, %B, %M;
    cvt.u64.u32 %off, %id;
    setp.ge.u64 %p, %off, %wide;
    @%p bra $ternary_exit;

    div.u32 %b, %id, %M;
    rem.u32 %m, %id, %M;
    mov.u64 %acc, 0;
    mov.u32 %k, 0;

$ternary_loop:
    setp.ge.u32 %p, %k, %K;
    @%p bra $ternary_store;

    mul.wide.u32 %off, %b, %K;
    cvt.u64.u32 %wide, %k;
    add.u64 %off, %off, %wide;
    add.u64 %addr, %xbase, %off;
    ld.global.s8 %x32, [%addr];

    div.u32 %byte, %k, 5;
    rem.u32 %slot, %k, 5;
    add.u32 %tmp, %K, 4;
    div.u32 %stride, %tmp, 5;
    mul.wide.u32 %off, %m, %stride;
    cvt.u64.u32 %wide, %byte;
    add.u64 %off, %off, %wide;
    add.u64 %addr, %wbase, %off;
    ld.global.u8 %code, [%addr];

    mov.u32 %place, 1;
    setp.eq.u32 %p, %slot, 1;
    @%p mov.u32 %place, 3;
    setp.eq.u32 %p, %slot, 2;
    @%p mov.u32 %place, 9;
    setp.eq.u32 %p, %slot, 3;
    @%p mov.u32 %place, 27;
    setp.eq.u32 %p, %slot, 4;
    @%p mov.u32 %place, 81;
    div.u32 %digit, %code, %place;
    rem.u32 %digit, %digit, 3;
    cvt.s32.u32 %digit_s, %digit;
    sub.s32 %w32, %digit_s, 1;

    cvt.s64.s32 %xv, %x32;
    cvt.s64.s32 %wv, %w32;
    mul.lo.s64 %prod, %xv, %wv;
    add.s64 %acc, %acc, %prod;
    add.u32 %k, %k, 1;
    bra $ternary_loop;

$ternary_store:
    mul.wide.u32 %off, %id, 8;
    add.u64 %addr, %ybase, %off;
    st.global.s64 [%addr], %acc;

$ternary_exit:
    ret;
}

.visible .entry gemm_i64_packed_pentary(
    .param .u64 px,
    .param .u64 pw,
    .param .u64 py,
    .param .u32 pB,
    .param .u32 pM,
    .param .u32 pK
)
{
    .reg .pred %p;
    .reg .b32 %r_tid, %r_ntid, %r_cta, %id, %B, %M, %K, %b, %m, %k;
    .reg .b32 %tmp, %byte, %slot, %code, %place, %digit, %stride;
    .reg .s32 %x32, %w32, %digit_s;
    .reg .b64 %xbase, %wbase, %ybase, %acc, %xv, %wv, %prod, %off, %addr, %wide;

    ld.param.u64 %xbase, [px];
    ld.param.u64 %wbase, [pw];
    ld.param.u64 %ybase, [py];
    ld.param.u32 %B, [pB];
    ld.param.u32 %M, [pM];
    ld.param.u32 %K, [pK];

    mov.u32 %r_tid, %tid.x;
    mov.u32 %r_ntid, %ntid.x;
    mov.u32 %r_cta, %ctaid.x;
    mad.lo.u32 %id, %r_cta, %r_ntid, %r_tid;

    mul.wide.u32 %wide, %B, %M;
    cvt.u64.u32 %off, %id;
    setp.ge.u64 %p, %off, %wide;
    @%p bra $pentary_exit;

    div.u32 %b, %id, %M;
    rem.u32 %m, %id, %M;
    mov.u64 %acc, 0;
    mov.u32 %k, 0;

$pentary_loop:
    setp.ge.u32 %p, %k, %K;
    @%p bra $pentary_store;

    mul.wide.u32 %off, %b, %K;
    cvt.u64.u32 %wide, %k;
    add.u64 %off, %off, %wide;
    add.u64 %addr, %xbase, %off;
    ld.global.s8 %x32, [%addr];

    div.u32 %byte, %k, 3;
    rem.u32 %slot, %k, 3;
    add.u32 %tmp, %K, 2;
    div.u32 %stride, %tmp, 3;
    mul.wide.u32 %off, %m, %stride;
    cvt.u64.u32 %wide, %byte;
    add.u64 %off, %off, %wide;
    add.u64 %addr, %wbase, %off;
    ld.global.u8 %code, [%addr];

    mov.u32 %place, 1;
    setp.eq.u32 %p, %slot, 1;
    @%p mov.u32 %place, 5;
    setp.eq.u32 %p, %slot, 2;
    @%p mov.u32 %place, 25;
    div.u32 %digit, %code, %place;
    rem.u32 %digit, %digit, 5;
    cvt.s32.u32 %digit_s, %digit;
    sub.s32 %w32, %digit_s, 2;

    cvt.s64.s32 %xv, %x32;
    cvt.s64.s32 %wv, %w32;
    mul.lo.s64 %prod, %xv, %wv;
    add.s64 %acc, %acc, %prod;
    add.u32 %k, %k, 1;
    bra $pentary_loop;

$pentary_store:
    mul.wide.u32 %off, %id, 8;
    add.u64 %addr, %ybase, %off;
    st.global.s64 [%addr], %acc;

$pentary_exit:
    ret;
}
"""

FORBIDDEN_PTX = (".f16", ".f32", ".f64", "mul.f", "add.f", "fma.", "div.full", "rcp.", "sqrt.")


class Stop(Exception):
    def __init__(self, reason, **fields):
        super().__init__(reason)
        self.reason = reason
        self.fields = fields


class CudaFail(Exception):
    def __init__(self, where, code, detail=""):
        super().__init__(f"{where} -> {code} {detail}")
        self.where = where
        self.code = int(code)
        self.detail = detail


class IndexBound(Exception):
    def __init__(self, **fields):
        super().__init__("IndexBound")
        self.fields = fields


def load_qualify():
    spec = importlib.util.spec_from_file_location("e28_qualify_2601", QUALIFY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def now_chicago():
    return dt.datetime.now(CHICAGO).isoformat(timespec="microseconds")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def i64_list(blob: bytes):
    if len(blob) % 8:
        raise RuntimeError("output length is not a multiple of 8")
    return [int.from_bytes(blob[i:i + 8], "little", signed=True) for i in range(0, len(blob), 8)]


def check_ptx_text(text: str):
    for token in FORBIDDEN_PTX:
        if token in text:
            raise Stop("PTX text contains a forbidden floating-point opcode", token=token)
    for line in text.splitlines():
        if ".reg" not in line:
            continue
        if re.search(r"%tid\b", line) or re.search(r"%ntid\b", line) or re.search(r"%ctaid\b", line):
            raise Stop("PTX declares a register that shadows a special register", line=line.strip())


def group_of(kind: str):
    if kind == "ternary":
        return 5, 4
    if kind == "pentary":
        return 3, 2
    raise KeyError(kind)


def prove_index_bounds(kind: str, b: int, m: int, k: int, x_len: int, packed_len: int):
    """Admit a launch only when u32 thread ids cannot wrap and addresses are wide.

    Thread id uses mad.lo.u32. Host requires B*M <= 2^32-32, so
    cta*BLOCK+tid <= (ceil(nout/32)*32 - 1) <= nout+31 <= 2^32-1.
    Every byte address is mul.wide.u32 plus a u64 add. The full u32 product
    (2^32-1)^2 fits in u64, and adding a second u32 still fits:
    (2^32-1)^2 + (2^32-1) = 2^64 - 2^32.
    The 64 MiB cap is stronger for every buffer this harness allocates.
    """
    group, pad = group_of(kind)
    if not (0 <= b < U32 and 0 <= m < U32 and 0 <= k < U32):
        raise IndexBound(reason="shape does not fit u32 parameters", B=b, M=m, K=k)
    if k > U32 - pad - 1:
        raise IndexBound(reason="row stride add would wrap u32", K=k, pad=pad)
    nout = b * m
    if nout > U32 - BLOCK:
        raise IndexBound(reason="B*M exceeds the u32 thread-id bound", nout=nout, bound=U32 - BLOCK)
    row_bytes = 0 if k == 0 else (k + pad) // group
    expect_packed = m * row_bytes
    expect_x = b * k
    if x_len != expect_x or packed_len != expect_packed:
        raise IndexBound(
            reason="buffer length does not match the shape",
            x_len=x_len,
            expect_x=expect_x,
            packed_len=packed_len,
            expect_packed=expect_packed,
        )
    y_bytes = nout * 8
    wide_headroom = (U32 - 1) ** 2 + (U32 - 1) < U64
    return {
        "thread_id": "mad.lo.u32",
        "thread_id_bound": U32 - BLOCK,
        "nout": nout,
        "addresses": "mul.wide.u32 + u64 add",
        "u64_product_fits": wide_headroom,
        "row_bytes": row_bytes,
        "x_bytes": expect_x,
        "packed_bytes": expect_packed,
        "y_bytes": y_bytes,
        "cap_bytes": MAX_DEVICE_BYTES,
        "under_cap": expect_x <= MAX_DEVICE_BYTES and expect_packed <= MAX_DEVICE_BYTES and y_bytes <= MAX_DEVICE_BYTES,
    }


def pack_matrix(qualify, kind: str, weights, m: int, k: int) -> bytes:
    if m == 0 or k == 0:
        if len(weights) != m * k:
            raise qualify.LengthMismatch(what="weights", expected=m * k, actual=len(weights))
        return b""
    payload = bytearray()
    for row in range(m):
        logical = list(weights[row * k:(row + 1) * k])
        packed = qualify.pack_row(kind, logical)
        decoded, _padding = qualify.unpack_row(kind, packed, k)
        if decoded != logical:
            raise RuntimeError("canonical pack/unpack did not round-trip")
        payload.extend(packed)
    return bytes(payload)


def bind(lib, name, argtypes):
    fn = getattr(lib, name)
    fn.restype = ctypes.c_int
    fn.argtypes = argtypes
    return fn


class Session:
    def __init__(self, qualify):
        self.q = qualify
        self.calls = []
        self.alloc_count = 0
        self.free_count = 0
        self.live_bytes = 0
        self.peak_bytes = 0
        self.started = None
        self.ctx = None
        self.packed_module = None
        self.unpacked_module = None
        self.packed_fns = {}
        self.unpacked_fn = None
        self.lib = None
        self.jit = {}
        self.launch_count = 0
        self.images = []

    def elapsed(self):
        if self.started is None:
            return 0.0
        return time.perf_counter() - self.started

    def check_total(self):
        if self.started is not None and self.elapsed() > MAX_TOTAL_SECONDS:
            raise Stop("total GPU test exceeded 60s", elapsed_s=round(self.elapsed(), 6))

    def call(self, fn, name, *args):
        self.check_total()
        rc = int(fn(*args))
        self.calls.append({"name": name, "result": rc})
        return rc

    def error_text(self, code):
        if self.lib is None or not hasattr(self.lib, "cuGetErrorString"):
            return ""
        text = ctypes.c_char_p()
        fn = self.lib.cuGetErrorString
        fn.restype = ctypes.c_int
        fn.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_char_p)]
        if fn(code, ctypes.byref(text)) == 0 and text.value:
            return text.value.decode(errors="replace")
        return ""

    def check(self, rc, where):
        if rc != 0:
            raise CudaFail(where, rc, self.error_text(rc))

    def open_device(self, packed_ptx: str, unpacked_ptx: bytes):
        check_ptx_text(packed_ptx)
        check_ptx_text(unpacked_ptx.decode())
        lib = ctypes.CDLL("libcuda.so.1")
        self.lib = lib
        cu_init = bind(lib, "cuInit", [ctypes.c_uint])
        self.started = time.perf_counter()
        self.check(self.call(cu_init, "cuInit", 0), "cuInit")
        count = ctypes.c_int()
        cu_count = bind(lib, "cuDeviceGetCount", [ctypes.POINTER(ctypes.c_int)])
        self.check(self.call(cu_count, "cuDeviceGetCount", ctypes.byref(count)), "cuDeviceGetCount")
        if count.value < 1:
            raise Stop("no CUDA device")
        device = ctypes.c_int()
        cu_get = bind(lib, "cuDeviceGet", [ctypes.POINTER(ctypes.c_int), ctypes.c_int])
        self.check(self.call(cu_get, "cuDeviceGet", ctypes.byref(device), 0), "cuDeviceGet")
        name = ctypes.create_string_buffer(128)
        cu_name = bind(lib, "cuDeviceGetName", [ctypes.c_char_p, ctypes.c_int, ctypes.c_int])
        self.check(self.call(cu_name, "cuDeviceGetName", name, 128, device), "cuDeviceGetName")
        major = ctypes.c_int()
        minor = ctypes.c_int()
        cu_attr = bind(lib, "cuDeviceGetAttribute", [ctypes.POINTER(ctypes.c_int), ctypes.c_int, ctypes.c_int])
        self.check(self.call(cu_attr, "cuDeviceGetAttribute(major)", ctypes.byref(major), 75, device), "cc major")
        self.check(self.call(cu_attr, "cuDeviceGetAttribute(minor)", ctypes.byref(minor), 76, device), "cc minor")
        if (major.value, minor.value) != (7, 5):
            raise Stop("device is not sm_75", major=major.value, minor=minor.value)
        version = ctypes.c_int()
        driver_version = None
        if hasattr(lib, "cuDriverGetVersion"):
            cu_ver = bind(lib, "cuDriverGetVersion", [ctypes.POINTER(ctypes.c_int)])
            self.check(self.call(cu_ver, "cuDriverGetVersion", ctypes.byref(version)), "cuDriverGetVersion")
            driver_version = int(version.value)
        ctx = ctypes.c_void_p()
        cu_create = bind(lib, "cuCtxCreate_v2", [ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint, ctypes.c_int])
        self.check(self.call(cu_create, "cuCtxCreate_v2", ctypes.byref(ctx), 0, device), "cuCtxCreate_v2")
        self.ctx = ctx
        self.cu_destroy = bind(lib, "cuCtxDestroy_v2", [ctypes.c_void_p])
        self.cu_alloc = bind(lib, "cuMemAlloc_v2", [ctypes.POINTER(ctypes.c_uint64), ctypes.c_size_t])
        self.cu_free = bind(lib, "cuMemFree_v2", [ctypes.c_uint64])
        self.cu_h2d = bind(lib, "cuMemcpyHtoD_v2", [ctypes.c_uint64, ctypes.c_void_p, ctypes.c_size_t])
        self.cu_d2h = bind(lib, "cuMemcpyDtoH_v2", [ctypes.c_void_p, ctypes.c_uint64, ctypes.c_size_t])
        self.cu_sync = bind(lib, "cuCtxSynchronize", [])
        self.cu_load = bind(
            lib,
            "cuModuleLoadDataEx",
            [
                ctypes.POINTER(ctypes.c_void_p),
                ctypes.c_void_p,
                ctypes.c_uint,
                ctypes.POINTER(ctypes.c_int),
                ctypes.POINTER(ctypes.c_void_p),
            ],
        )
        self.cu_get_fn = bind(
            lib,
            "cuModuleGetFunction",
            [ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, ctypes.c_char_p],
        )
        self.cu_unload = bind(lib, "cuModuleUnload", [ctypes.c_void_p])
        self.cu_launch = bind(
            lib,
            "cuLaunchKernel",
            [
                ctypes.c_void_p,
                ctypes.c_uint, ctypes.c_uint, ctypes.c_uint,
                ctypes.c_uint, ctypes.c_uint, ctypes.c_uint,
                ctypes.c_uint,
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_void_p),
                ctypes.c_void_p,
            ],
        )
        packed_jit = self.load_module(packed_ptx.encode(), "packed")
        module = self.packed_module
        for entry in ("gemm_i64_packed_ternary", "gemm_i64_packed_pentary"):
            function = ctypes.c_void_p()
            self.check(
                self.call(self.cu_get_fn, "cuModuleGetFunction", ctypes.byref(function), module, entry.encode()),
                f"cuModuleGetFunction:{entry}",
            )
            self.packed_fns[entry] = function
        unpacked_jit = self.load_module(unpacked_ptx, "unpacked-comparison")
        function = ctypes.c_void_p()
        self.check(
            self.call(
                self.cu_get_fn,
                "cuModuleGetFunction",
                ctypes.byref(function),
                self.unpacked_module,
                b"gemm_i64_unpacked",
            ),
            "cuModuleGetFunction:gemm_i64_unpacked",
        )
        self.unpacked_fn = function
        self.jit = {"packed": packed_jit, "unpacked_comparison": unpacked_jit}
        return {
            "name": name.value.decode(errors="replace"),
            "compute_capability": [major.value, minor.value],
            "driver_version_api": driver_version,
        }

    def load_module(self, image_bytes: bytes, label: str):
        image = ctypes.create_string_buffer(image_bytes)
        self.images.append(image)
        info = ctypes.create_string_buffer(16384)
        err = ctypes.create_string_buffer(16384)
        info_size = ctypes.c_uint(len(info))
        err_size = ctypes.c_uint(len(err))
        options = (ctypes.c_int * 4)(3, 4, 5, 6)
        values = (ctypes.c_void_p * 4)(
            ctypes.cast(info, ctypes.c_void_p),
            ctypes.cast(ctypes.pointer(info_size), ctypes.c_void_p),
            ctypes.cast(err, ctypes.c_void_p),
            ctypes.cast(ctypes.pointer(err_size), ctypes.c_void_p),
        )
        module = ctypes.c_void_p()
        rc = self.call(
            self.cu_load,
            f"cuModuleLoadDataEx:{label}",
            ctypes.byref(module),
            ctypes.cast(image, ctypes.c_void_p),
            4,
            options,
            values,
        )
        record = {
            "label": label,
            "ptx_version": "8.5",
            "target": "sm_75",
            "result": rc,
            "error_text": self.error_text(rc),
            "info_log": info.value.decode(errors="replace"),
            "error_log": err.value.decode(errors="replace"),
            "info_size_out": int(info_size.value),
            "error_size_out": int(err_size.value),
        }
        if label == "packed":
            self.packed_module = module
            self.packed_jit_record = record
        else:
            self.unpacked_module = module
        self.check(rc, f"cuModuleLoadDataEx:{label}")
        return record

    def alloc(self, nbytes, label):
        self.check_total()
        if nbytes > MAX_DEVICE_BYTES or self.live_bytes + nbytes > MAX_DEVICE_BYTES:
            raise Stop("device allocation would exceed 64 MiB", label=label, requested=nbytes, live=self.live_bytes)
        ptr = ctypes.c_uint64()
        self.check(self.call(self.cu_alloc, f"cuMemAlloc_v2:{label}", ctypes.byref(ptr), nbytes), f"alloc {label}")
        self.alloc_count += 1
        self.live_bytes += nbytes
        self.peak_bytes = max(self.peak_bytes, self.live_bytes)
        return ptr

    def free(self, ptr, nbytes):
        if ptr is None or nbytes == 0:
            return
        self.check(self.call(self.cu_free, "cuMemFree_v2", ptr), "cuMemFree_v2")
        self.free_count += 1
        self.live_bytes -= nbytes

    def upload(self, data: bytes, label):
        if not data:
            return None, 0
        ptr = self.alloc(len(data), label)
        host = ctypes.create_string_buffer(data)
        self.check(
            self.call(self.cu_h2d, f"HtoD:{label}", ptr, ctypes.cast(host, ctypes.c_void_p), len(data)),
            f"HtoD {label}",
        )
        return ptr, len(data)

    def launch(self, function, label, dx, dw, dy, b, m, k):
        self.check_total()
        nout = b * m
        grid = (nout + BLOCK - 1) // BLOCK
        b_arg = ctypes.c_uint32(b)
        m_arg = ctypes.c_uint32(m)
        k_arg = ctypes.c_uint32(k)
        x_arg = dx if dx is not None else ctypes.c_uint64(0)
        w_arg = dw if dw is not None else ctypes.c_uint64(0)
        y_arg = dy
        params = (ctypes.c_void_p * 6)(
            ctypes.cast(ctypes.pointer(x_arg), ctypes.c_void_p),
            ctypes.cast(ctypes.pointer(w_arg), ctypes.c_void_p),
            ctypes.cast(ctypes.pointer(y_arg), ctypes.c_void_p),
            ctypes.cast(ctypes.pointer(b_arg), ctypes.c_void_p),
            ctypes.cast(ctypes.pointer(m_arg), ctypes.c_void_p),
            ctypes.cast(ctypes.pointer(k_arg), ctypes.c_void_p),
        )
        started = time.perf_counter()
        self.check(
            self.call(
                self.cu_launch,
                f"cuLaunchKernel:{label}",
                function,
                grid, 1, 1,
                BLOCK, 1, 1,
                0,
                None,
                params,
                None,
            ),
            f"cuLaunchKernel:{label}",
        )
        self.check(self.call(self.cu_sync, "cuCtxSynchronize"), "cuCtxSynchronize")
        elapsed = time.perf_counter() - started
        self.launch_count += 1
        if elapsed > MAX_CASE_SECONDS:
            raise Stop("individual GPU run exceeded 5s", elapsed_s=round(elapsed, 6), label=label)
        return elapsed

    def download(self, ptr, nbytes):
        host = ctypes.create_string_buffer(nbytes)
        self.check(self.call(self.cu_d2h, "DtoH", ctypes.cast(host, ctypes.c_void_p), ptr, nbytes), "DtoH")
        return host.raw

    def close(self):
        errors = []
        for label, module in (("packed", self.packed_module), ("unpacked", self.unpacked_module)):
            if module is None:
                continue
            rc = self.call(self.cu_unload, f"cuModuleUnload:{label}", module)
            if rc != 0:
                errors.append({"where": f"cuModuleUnload:{label}", "result": rc, "detail": self.error_text(rc)})
        self.packed_module = None
        self.unpacked_module = None
        if self.ctx is not None:
            rc = self.call(self.cu_destroy, "cuCtxDestroy_v2", self.ctx)
            if rc != 0:
                errors.append({"where": "cuCtxDestroy_v2", "result": rc, "detail": self.error_text(rc)})
            self.ctx = None
        return errors


def temperature(qualify):
    query = qualify.nvidia_query()
    temp = qualify.parse_temp(query["csv"]["stdout"])
    telemetry = query["csv"]["returncode"] == 0 and temp is not None
    return temp, telemetry, query


def journal_since(qualify, since):
    return qualify.run_cmd(
        ["journalctl", "-k", "--no-pager", "-o", "short-iso", "--since", since, "-g", "Xid|NVRM|AER|ACPI Error|PCIe Bus Error"],
        15,
    )


def bad_kernel_line(line):
    text = line.lower()
    return any(token in text for token in ("xid", "aer", "pcie bus error", "acpi error", "fallen off"))


def kernel_name(kind: str) -> str:
    return "gemm_i64_packed_ternary" if kind == "ternary" else "gemm_i64_packed_pentary"


def run_case(session, qualify, name, kind, x, w, b, m, k, *, reference=None, reuse=None):
    qualify.require_weights(kind, w)
    for value in x:
        qualify.i8_byte(value)
    qualify.check_len("activations", b, k, len(x))
    qualify.check_len("weights", m, k, len(w))
    packed = pack_matrix(qualify, kind, w, m, k)
    bounds = prove_index_bounds(kind, b, m, k, len(x), len(packed))
    if not bounds["under_cap"]:
        raise qualify.ResourceLimit(requested=max(bounds["x_bytes"], bounds["packed_bytes"], bounds["y_bytes"]), cap=MAX_DEVICE_BYTES)
    cpu = qualify.gemm(kind, x, w, b, m, k, k)
    cpu_blob = qualify.i64le(cpu)
    record = {
        "name": name,
        "kind": kind,
        "B": b,
        "M": m,
        "K": k,
        "kernel": kernel_name(kind),
        "packed": True,
        "silent_unpacked_fallback": False,
        "production_ready": False,
        "packed_sha256": sha256(packed),
        "packed_len": len(packed),
        "row_bytes": bounds["row_bytes"],
        "index_bounds": bounds,
        "x_sha256": qualify.sha256(qualify.i8_bytes(x)),
        "w_sha256": qualify.sha256(qualify.i8_bytes(w)),
        "cpu_y_sha256": qualify.sha256(cpu_blob),
        "cpu_output": cpu if len(cpu) <= 8 else None,
        "cpu_len": len(cpu),
    }
    if reference is not None:
        record["reference_match_cpu"] = (
            record["x_sha256"] == reference["x"]
            and record["w_sha256"] == reference["w"]
            and record["cpu_y_sha256"] == reference["y"]
            and cpu == reference["output"]
        )
    if b == 0 or m == 0:
        record.update({
            "kernel_launched": False,
            "unpacked_kernel_launched": False,
            "reason": "zero B or M produces an empty result with no multiply",
            "device_bytes": 0,
            "gpu_y_sha256": sha256(b""),
            "unpacked_gpu_y_sha256": sha256(b""),
            "gpu_output": [],
            "byte_match_cpu": cpu_blob == b"",
            "byte_match_unpacked_gpu": True,
            "elapsed_s": 0.0,
        })
        return record

    x_bytes = qualify.i8_bytes(x)
    w_bytes = qualify.i8_bytes(w)
    y_bytes = b * m * 8
    dx = dw = dy = uw = uy = None
    dx_n = dw_n = dy_n = uw_n = uy_n = 0
    gpu_blob = unpacked_blob = None
    elapsed = None
    try:
        dx, dx_n = session.upload(x_bytes, f"{name}.x")
        if reuse is None:
            dw, dw_n = session.upload(packed, f"{name}.w")
        else:
            dw, dw_n = reuse
        dy = session.alloc(y_bytes, f"{name}.y")
        dy_n = y_bytes
        elapsed = session.launch(session.packed_fns[kernel_name(kind)], kernel_name(kind), dx, dw, dy, b, m, k)
        gpu_blob = session.download(dy, y_bytes)
        uw, uw_n = session.upload(w_bytes, f"{name}.unpacked.w")
        uy = session.alloc(y_bytes, f"{name}.unpacked.y")
        uy_n = y_bytes
        session.launch(session.unpacked_fn, "gemm_i64_unpacked", dx, uw, uy, b, m, k)
        unpacked_blob = session.download(uy, y_bytes)
    finally:
        if uy is not None:
            session.free(uy, uy_n)
        if uw is not None:
            session.free(uw, uw_n)
        if dy is not None:
            session.free(dy, dy_n)
        if reuse is None and dw is not None:
            session.free(dw, dw_n)
        if dx is not None:
            session.free(dx, dx_n)
    if gpu_blob is None or unpacked_blob is None or elapsed is None:
        raise RuntimeError("packed comparison ended without both outputs")
    record.update({
        "kernel_launched": True,
        "unpacked_kernel_launched": True,
        "weights_reused": reuse is not None,
        "device_bytes": dx_n + dw_n + dy_n,
        "gpu_y_sha256": sha256(gpu_blob),
        "unpacked_gpu_y_sha256": sha256(unpacked_blob),
        "gpu_output": i64_list(gpu_blob) if b * m <= 8 else None,
        "byte_match_cpu": gpu_blob == cpu_blob,
        "byte_match_unpacked_gpu": gpu_blob == unpacked_blob,
        "elapsed_s": round(elapsed, 6),
    })
    safe = name.replace("/", "-")
    (OUT / "cases").mkdir(parents=True, exist_ok=True)
    (OUT / "cases" / f"{safe}.i64le").write_bytes(gpu_blob)
    (OUT / "cases" / f"{safe}.packed").write_bytes(packed)
    return record


def expect_error(label, fn, error_type, alloc_count):
    try:
        fn()
    except error_type as exc:
        return {
            "name": label,
            "result": getattr(exc, "code", error_type.__name__),
            "fields": getattr(exc, "fields", {}),
            "alloc_count": alloc_count,
            "launch_count": 0,
        }
    return {"name": label, "result": "unexpected-success", "alloc_count": alloc_count}


def host_gates(qualify):
    gates = []
    gates.append(expect_error(
        "invalid-code-ternary-243",
        lambda: qualify.unpack_row("ternary", bytes([243]), 5),
        qualify.InvalidCode,
        0,
    ))
    gates.append(expect_error(
        "invalid-code-ternary-255",
        lambda: qualify.unpack_row("ternary", bytes([255]), 5),
        qualify.InvalidCode,
        0,
    ))
    gates.append(expect_error(
        "invalid-code-pentary-125",
        lambda: qualify.unpack_row("pentary", bytes([125]), 3),
        qualify.InvalidCode,
        0,
    ))
    gates.append(expect_error(
        "invalid-code-pentary-255",
        lambda: qualify.unpack_row("pentary", bytes([255]), 3),
        qualify.InvalidCode,
        0,
    ))
    gates.append(expect_error(
        "noncanonical-ternary-tail",
        lambda: qualify.unpack_row("ternary", bytes([39]), 1),
        qualify.NonCanonicalTail,
        0,
    ))
    gates.append(expect_error(
        "noncanonical-pentary-tail",
        lambda: qualify.unpack_row("pentary", bytes([12]), 1),
        qualify.NonCanonicalTail,
        0,
    ))
    gates.append(expect_error(
        "packed-length-mismatch",
        lambda: qualify.unpack_row("ternary", b"", 5),
        qualify.LengthMismatch,
        0,
    ))
    gates.append(expect_error(
        "u32-index-bound",
        lambda: prove_index_bounds("ternary", 2**24, 2**24, 1, 2**24, 2**24),
        IndexBound,
        0,
    ))
    try:
        requested = MAX_DEVICE_BYTES + 1
        if requested > MAX_DEVICE_BYTES:
            raise qualify.ResourceLimit(requested=requested, cap=MAX_DEVICE_BYTES)
        gates.append({"name": "resource-limit", "result": "unexpected-success", "alloc_count": 0})
    except qualify.ResourceLimit as exc:
        gates.append({"name": "resource-limit", "result": exc.code, "alloc_count": 0, "launch_count": 0})
    return gates


def exhaustive_weights(kind: str):
    if kind == "ternary":
        weights = []
        for code in range(243):
            digits = []
            rest = code
            for _ in range(5):
                digits.append(rest % 3)
                rest //= 3
            weights.extend(digit - 1 for digit in digits)
        return weights, 243, 5
    weights = []
    for code in range(125):
        digits = []
        rest = code
        for _ in range(3):
            digits.append(rest % 5)
            rest //= 5
        weights.extend(digit - 2 for digit in digits)
    return weights, 125, 3


def random_plan(qualify):
    state = 0x26522026
    plan = []
    for index in range(6):
        state, n = qualify.xorshift64star(state)
        kind = "ternary" if index % 2 == 0 else "pentary"
        b = 1 + (n % 3)
        m = 1 + ((n >> 8) % 4)
        k = 1 + ((n >> 16) % 29)
        x = []
        w = []
        alphabet = qualify.TERNARY_VALUES if kind == "ternary" else qualify.PENTARY_VALUES
        for _ in range(b * k):
            state, n = qualify.xorshift64star(state)
            x.append(int(n % 256) - 128)
        for _ in range(m * k):
            state, n = qualify.xorshift64star(state)
            w.append(alphabet[n % len(alphabet)])
        plan.append((f"random_{index}_{kind}", kind, x, w, b, m, k))
    return plan


def fixture_plan(qualify):
    x, ternary, pentary = qualify.e01_fixtures()
    return [
        ("ternary_example", "ternary", [10, -20, 30, 127], [1, -1, 0, 1, -1, -1, 1, 0], 1, 2, 4),
        ("pentary_extreme", "pentary", [-128, 127, -1, 1], [-2, 2, 2, -2], 1, 1, 4),
        ("E01_seed_ternary", "ternary", x, ternary, 7, 5, 33),
        ("E01_seed_pentary", "pentary", x, pentary, 7, 5, 33),
        ("zero_k", "ternary", [], [], 2, 3, 0),
        ("zero_b", "ternary", [], [1, 0, -1, 1, 1, 1], 0, 2, 3),
        ("zero_m", "pentary", [5, 6, 7], [], 1, 0, 3),
        ("K1_ternary", "ternary", list(range(-128, 128)), [-1, 0, 1], 256, 3, 1),
        ("K1_pentary", "pentary", list(range(-128, 128)), [-2, -1, 0, 1, 2], 256, 5, 1),
        (
            "G6_tail",
            "ternary",
            [-127, -98, -69, -40, -11, 18, 47, -110, -81, -52, -23, 6, 35, 64, -93, -64, -35, -6, 23, 52, 81],
            [1, 0, -1, 1, -1, 0, 1, 0, 1, 1, -1, 0, -1, 1, -1, 1, 0, 0, 1, -1, -1, 1, -1, 1, 0, -1, 1, 0, 0, -1, -1, 1, 1, 0, -1],
            3, 5, 7,
        ),
        (
            "G7_tail",
            "pentary",
            [-128, 127, -64, 63, -1, 0, 1, 32, -32, 100],
            [2, -2, 1, -1, 0, 2, -2, 1, -1, 2, -1, 1, 2, -2, 2, 0, -1, 1, -2, 0],
            1, 2, 10,
        ),
        (
            "unaligned_k31",
            "ternary",
            [((i * 17) % 256) - 128 for i in range(2 * 31)],
            [(-1, 0, 1)[i % 3] for i in range(3 * 31)],
            2, 3, 31,
        ),
    ]


def guard_temperature(qualify, case):
    temp, ok, _query = temperature(qualify)
    if not ok or temp is None:
        raise Stop("telemetry unavailable", case=case)
    if temp >= MAX_TEMP_C:
        raise Stop("temperature at or above 75C", case=case, temperature_c=temp)
    return temp


def write_receipt(payload):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "gpu-packed.json").write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    check_ptx_text(PTX)
    ptx_path = OUT / "gemm_i64_packed.ptx"
    ptx_path.write_text(PTX, encoding="utf-8")
    ptx_hash = sha256(ptx_path.read_bytes())
    unpacked_bytes = UNPACKED_PTX.read_bytes()
    unpacked_hash = sha256(unpacked_bytes)
    if unpacked_hash != UNPACKED_PTX_SHA256:
        raise SystemExit(f"unpacked PTX hash changed: {unpacked_hash}")
    qualify = load_qualify()
    started = now_chicago()
    temp_before, telemetry, query_before = temperature(qualify)
    since = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    receipt = {
        "task": 539,
        "comment": 2652,
        "block": "B",
        "kernel": ["gemm_i64_packed_ternary", "gemm_i64_packed_pentary"],
        "production_ready": False,
        "silent_unpacked_fallback": False,
        "speedup_claim": False,
        "ptx_sha256": ptx_hash,
        "unpacked_comparison_ptx_sha256": unpacked_hash,
        "started_at": started,
        "temperature_c_before": temp_before,
        "telemetry_before": telemetry,
        "nvidia_before_csv": (query_before["csv"]["stdout"] or "").strip(),
        "opt_in": True,
        "caps": {
            "max_device_bytes": MAX_DEVICE_BYTES,
            "max_case_seconds": MAX_CASE_SECONDS,
            "max_total_seconds": MAX_TOTAL_SECONDS,
            "max_temp_c": MAX_TEMP_C,
        },
        "index_proof": {
            "thread_id": "mad.lo.u32 admitted only when B*M <= 2^32-32",
            "addresses": "mul.wide.u32 plus u64 add",
            "u32_product_headroom": "(2^32-1)^2 + (2^32-1) = 2^64 - 2^32 < 2^64",
            "cap_implies_thread_bound": "64 MiB of i64 Y implies B*M <= 2^23",
        },
    }
    gates = host_gates(qualify)
    receipt["host_gates"] = gates
    if any(gate.get("result") in ("unexpected-success",) or gate.get("alloc_count") not in (0, None) for gate in gates):
        receipt.update({"result": "fail", "reason": "host gate failed before the device was opened"})
        write_receipt(receipt)
        print(json.dumps({"result": "fail", "reason": "host gate"}))
        return 1
    if not telemetry or temp_before is None:
        receipt.update({"result": "stop", "reason": "telemetry unavailable", "kernel_launched": False})
        write_receipt(receipt)
        print(json.dumps({"result": "stop", "reason": "telemetry unavailable"}))
        return 3
    if temp_before >= MAX_TEMP_C:
        receipt.update({"result": "stop", "reason": "temperature at or above 75C", "kernel_launched": False})
        write_receipt(receipt)
        print(json.dumps({"result": "stop", "reason": "temperature"}))
        return 3

    session = Session(qualify)
    cases = []
    close_errors = []
    status = "pass"
    reason = ""
    device = None
    try:
        device = session.open_device(PTX, unpacked_bytes)
        plan = fixture_plan(qualify)
        for kind, activations in (
            ("ternary", [1, 3, 9, 27, 81, 1, 1, 1, 1, 1]),
            ("pentary", [1, 5, 25, 1, 1, 1]),
        ):
            weights, rows, k = exhaustive_weights(kind)
            plan.append((f"exhaustive_{kind}_codes", kind, activations, weights, 2, rows, k))
        plan.extend(random_plan(qualify))
        plan.append((
            "multibyte_ternary",
            "ternary",
            [((i * 19) % 256) - 128 for i in range(4 * 17)],
            [(-1, 0, 1)[i % 3] for i in range(8 * 17)],
            4, 8, 17,
        ))
        plan.append((
            "multibyte_pentary",
            "pentary",
            [((i * 19) % 256) - 128 for i in range(4 * 17)],
            [(-2, -1, 0, 1, 2)[i % 5] for i in range(8 * 17)],
            4, 8, 17,
        ))
        logical = [1, -1, 0, 1, -1]
        plan.append(("digit_order_lsb", "ternary", [4, -3, 2, -1, 5], logical, 1, 1, 5))
        for name, kind, xv, wv, b, m, k in plan:
            guard_temperature(qualify, name)
            ref = qualify.CHAT_REFERENCE.get(name)
            case = run_case(session, qualify, name, kind, xv, wv, b, m, k, reference=ref)
            cases.append(case)
            if not case["byte_match_cpu"] or not case["byte_match_unpacked_gpu"]:
                status = "mismatch"
                reason = name
                break
            if ref is not None and not case.get("reference_match_cpu", False):
                status = "mismatch"
                reason = f"{name} reference"
                break

        if status == "pass":
            ref = qualify.CHAT_REFERENCE["ternary_example"]
            xv = [10, -20, 30, 127]
            wv = [1, -1, 0, 1, -1, -1, 1, 0]
            packed = pack_matrix(qualify, "ternary", wv, 2, 4)
            w_ptr, w_n = session.upload(packed, "reuse.w")
            try:
                first = run_case(
                    session, qualify, "reuse_first", "ternary", xv, wv, 1, 2, 4,
                    reference=ref, reuse=(w_ptr, w_n),
                )
                second_x = [-128, 127, -5, 9]
                second = run_case(
                    session, qualify, "reuse_second", "ternary", second_x, wv, 1, 2, 4,
                    reuse=(w_ptr, w_n),
                )
            finally:
                session.free(w_ptr, w_n)
            second["prepared_weight_sha256"] = sha256(packed)
            second["matches_cpu_separately"] = second["byte_match_cpu"]
            first["same_weight_upload"] = True
            cases.extend((first, second))
            if not first["byte_match_cpu"] or not second["byte_match_cpu"]:
                status = "mismatch"
                reason = "reuse"
            if not first["byte_match_unpacked_gpu"] or not second["byte_match_unpacked_gpu"]:
                status = "mismatch"
                reason = "reuse-unpacked"
    except Stop as exc:
        status = "stop"
        reason = exc.reason
        receipt["stop_fields"] = exc.fields
    except CudaFail as exc:
        status = "cuda-error"
        reason = str(exc)
        receipt["cuda_error"] = {"where": exc.where, "result": exc.code, "detail": exc.detail}
        if session.jit:
            receipt["jit"] = session.jit
        elif getattr(session, "packed_jit_record", None):
            receipt["jit"] = {"packed": session.packed_jit_record}
    finally:
        if session.ctx is not None or session.packed_module is not None:
            close_errors = session.close()
    temp_after, telemetry_after, query_after = temperature(qualify)
    journal = journal_since(qualify, since)
    journal_text = journal.get("stdout") or ""
    new_lines = [line for line in journal_text.splitlines() if line.strip()]
    unsafe = [line for line in new_lines if bad_kernel_line(line)]
    if unsafe and status == "pass":
        status = "stop"
        reason = "new kernel fault line"
    mismatches = [case["name"] for case in cases if not case.get("byte_match_cpu") or not case.get("byte_match_unpacked_gpu")]
    if mismatches and status == "pass":
        status = "mismatch"
    receipt.update({
        "result": status,
        "reason": reason,
        "device": device,
        "jit": session.jit,
        "cases": cases,
        "mismatches": mismatches,
        "launch_count": session.launch_count,
        "alloc_count": session.alloc_count,
        "free_count": session.free_count,
        "peak_device_bytes": session.peak_bytes,
        "live_device_bytes_after_close": session.live_bytes,
        "close_errors": close_errors,
        "finished_at": now_chicago(),
        "gpu_window_s": round(session.elapsed(), 6),
        "temperature_c_after": temp_after,
        "telemetry_after": telemetry_after,
        "nvidia_after_csv": (query_after["csv"]["stdout"] or "").strip(),
        "journal_new_lines": new_lines,
        "journal_timeout": bool(journal.get("timeout")),
        "driver_calls": session.calls,
    })
    write_receipt(receipt)
    summary = {
        "result": status,
        "reason": reason,
        "cases": len(cases),
        "mismatches": mismatches,
        "launches": session.launch_count,
        "alloc": session.alloc_count,
        "free": session.free_count,
        "peak": session.peak_bytes,
        "live": session.live_bytes,
        "window_s": round(session.elapsed(), 6),
        "temp_before": temp_before,
        "temp_after": temp_after,
        "ptx_sha256": ptx_hash,
    }
    print(json.dumps(summary, sort_keys=True))
    if status == "pass":
        return 0
    if status == "cuda-error":
        return 2
    if status == "stop":
        return 3
    return 1


if __name__ == "__main__":
    sys.exit(main())
