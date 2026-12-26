#!/usr/bin/env python3
"""Experimental unpacked sm_75 PTX reference for Vikunja #539 comment #2629.

Scratch only. Uses the installed libcuda Driver API. No packages, no
repository writes, no floating-point instructions. This is not the packed
production kernel described in packed-kernel-contract.md.
"""

from __future__ import annotations

import ctypes
import datetime as dt
import importlib.util
import json
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

SCRATCH = Path("/home/alex/e28-scratch-539")
OUT = SCRATCH / "rerun-2629" / "gpu-ptx"
QUALIFY = SCRATCH / "qualify.py"
CHICAGO = ZoneInfo("America/Chicago")
MAX_DEVICE_BYTES = 64 * 1024 * 1024
MAX_CASE_SECONDS = 5.0
MAX_TOTAL_SECONDS = 60.0
MAX_TEMP_C = 75.0
BLOCK = 32

PTX = r"""
.version 8.5
.target sm_75
.address_size 64

// Unpacked reference only: Y[b, m] = sum_k X[b, k] * W[m, k]
// X and W are signed i8. Y is signed i64. No floating-point ops.
.visible .entry gemm_i64_unpacked(
    .param .u64 px,
    .param .u64 pw,
    .param .u64 py,
    .param .u32 pB,
    .param .u32 pM,
    .param .u32 pK
)
{
    .reg .pred %p;
    .reg .b32 %r_tid, %r_ntid, %r_cta, %id, %B, %M, %K, %b, %m, %k, %tmp, %nout;
    .reg .s32 %x32, %w32;
    .reg .b64 %xbase, %wbase, %ybase, %acc, %xv, %wv, %prod, %off, %addr;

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

    mul.lo.u32 %nout, %B, %M;
    setp.ge.u32 %p, %id, %nout;
    @%p bra $exit;

    div.u32 %b, %id, %M;
    rem.u32 %m, %id, %M;

    mov.u64 %acc, 0;
    mov.u32 %k, 0;

$loop:
    setp.ge.u32 %p, %k, %K;
    @%p bra $store;

    mul.lo.u32 %tmp, %b, %K;
    add.u32 %tmp, %tmp, %k;
    cvt.u64.u32 %off, %tmp;
    add.u64 %addr, %xbase, %off;
    ld.global.s8 %x32, [%addr];

    mul.lo.u32 %tmp, %m, %K;
    add.u32 %tmp, %tmp, %k;
    cvt.u64.u32 %off, %tmp;
    add.u64 %addr, %wbase, %off;
    ld.global.s8 %w32, [%addr];

    cvt.s64.s32 %xv, %x32;
    cvt.s64.s32 %wv, %w32;
    mul.lo.s64 %prod, %xv, %wv;
    add.s64 %acc, %acc, %prod;

    add.u32 %k, %k, 1;
    bra $loop;

$store:
    mul.wide.u32 %off, %id, 8;
    add.u64 %addr, %ybase, %off;
    st.global.s64 [%addr], %acc;

$exit:
    ret;
}
"""

FORBIDDEN_PTX = (".f16", ".f32", ".f64", "mul.f", "add.f", "fma.", "div.full", "rcp.", "sqrt.")


def load_qualify():
    spec = importlib.util.spec_from_file_location("e28_qualify_2601", QUALIFY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def now_chicago():
    return dt.datetime.now(CHICAGO).isoformat(timespec="microseconds")


def i64_list(blob: bytes):
    if len(blob) % 8:
        raise RuntimeError("GPU output length is not a multiple of 8")
    return [int.from_bytes(blob[i:i + 8], "little", signed=True) for i in range(0, len(blob), 8)]


class Stop(Exception):
    def __init__(self, reason, **fields):
        super().__init__(reason)
        self.reason = reason
        self.fields = fields


class CudaFail(Exception):
    def __init__(self, where, code, detail=""):
        super().__init__(f"{where} -> {code} {detail}")
        self.where = where
        self.code = code
        self.detail = detail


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
        self.live_bytes = 0
        self.peak_bytes = 0
        self.allocations = []
        self.started = None
        self.ctx = None
        self.module = None
        self.function = None
        self.lib = None
        self.jit = {}
        self.launch_count = 0
        self.refused = []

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

    def refuse_oversize(self, nbytes):
        if nbytes > MAX_DEVICE_BYTES:
            self.refused.append({"requested": nbytes, "cap": MAX_DEVICE_BYTES, "alloc_count": self.alloc_count})
            raise self.q.ResourceLimit(requested=nbytes, cap=MAX_DEVICE_BYTES)

    def open_device(self):
        for token in FORBIDDEN_PTX:
            if token in PTX:
                raise Stop("PTX text contains a forbidden floating-point opcode", token=token)
        lib = ctypes.CDLL("libcuda.so.1")
        self.lib = lib
        cu_init = bind(lib, "cuInit", [ctypes.c_uint])
        self.started = time.perf_counter()
        self.check(self.call(cu_init, "cuInit", 0), "cuInit")
        cu_count = bind(lib, "cuDeviceGetCount", [ctypes.POINTER(ctypes.c_int)])
        count = ctypes.c_int()
        self.check(self.call(cu_count, "cuDeviceGetCount", ctypes.byref(count)), "cuDeviceGetCount")
        if count.value < 1:
            raise Stop("no CUDA device")
        cu_get = bind(lib, "cuDeviceGet", [ctypes.POINTER(ctypes.c_int), ctypes.c_int])
        device = ctypes.c_int()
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
        image = ctypes.create_string_buffer(PTX.encode())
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
            "cuModuleLoadDataEx",
            ctypes.byref(module),
            ctypes.cast(image, ctypes.c_void_p),
            4,
            options,
            values,
        )
        self.jit = {
            "ptx_version": "8.5",
            "target": "sm_75",
            "result": rc,
            "error_text": self.error_text(rc),
            "info_log": info.value.decode(errors="replace"),
            "error_log": err.value.decode(errors="replace"),
            "info_size_out": int(info_size.value),
            "error_size_out": int(err_size.value),
        }
        self.check(rc, "cuModuleLoadDataEx")
        self.module = module
        function = ctypes.c_void_p()
        self.check(
            self.call(self.cu_get_fn, "cuModuleGetFunction", ctypes.byref(function), module, b"gemm_i64_unpacked"),
            "cuModuleGetFunction",
        )
        self.function = function
        return {
            "name": name.value.decode(errors="replace"),
            "compute_capability": [major.value, minor.value],
            "driver_version_api": driver_version,
        }

    def alloc(self, nbytes, label):
        self.check_total()
        if nbytes > MAX_DEVICE_BYTES or self.live_bytes + nbytes > MAX_DEVICE_BYTES:
            self.refused.append({
                "label": label,
                "requested": nbytes,
                "live": self.live_bytes,
                "cap": MAX_DEVICE_BYTES,
                "alloc_count": self.alloc_count,
            })
            raise Stop("device allocation would exceed 64 MiB", label=label, requested=nbytes)
        ptr = ctypes.c_uint64()
        self.check(self.call(self.cu_alloc, f"cuMemAlloc_v2:{label}", ctypes.byref(ptr), nbytes), f"alloc {label}")
        self.alloc_count += 1
        self.live_bytes += nbytes
        self.peak_bytes = max(self.peak_bytes, self.live_bytes)
        self.allocations.append({"label": label, "bytes": nbytes, "ptr": int(ptr.value)})
        return ptr

    def free(self, ptr, nbytes):
        if ptr is None:
            return
        self.check(self.call(self.cu_free, "cuMemFree_v2", ptr), "cuMemFree_v2")
        self.live_bytes -= nbytes

    def upload(self, data: bytes, label):
        if not data:
            return None, 0
        ptr = self.alloc(len(data), label)
        host = ctypes.create_string_buffer(data)
        self.check(self.call(self.cu_h2d, f"HtoD:{label}", ptr, ctypes.cast(host, ctypes.c_void_p), len(data)), f"HtoD {label}")
        return ptr, len(data)

    def launch(self, dx, dw, dy, b, m, k):
        self.check_total()
        nout = b * m
        grid = (nout + BLOCK - 1) // BLOCK
        b_arg = ctypes.c_uint32(b)
        m_arg = ctypes.c_uint32(m)
        k_arg = ctypes.c_uint32(k)
        x_arg = dx if dx is not None else ctypes.c_uint64(0)
        w_arg = dw if dw is not None else ctypes.c_uint64(0)
        params = (ctypes.c_void_p * 6)(
            ctypes.cast(ctypes.pointer(x_arg), ctypes.c_void_p),
            ctypes.cast(ctypes.pointer(w_arg), ctypes.c_void_p),
            ctypes.cast(ctypes.pointer(dy), ctypes.c_void_p),
            ctypes.cast(ctypes.pointer(b_arg), ctypes.c_void_p),
            ctypes.cast(ctypes.pointer(m_arg), ctypes.c_void_p),
            ctypes.cast(ctypes.pointer(k_arg), ctypes.c_void_p),
        )
        started = time.perf_counter()
        self.check(
            self.call(
                self.cu_launch,
                "cuLaunchKernel",
                self.function,
                grid, 1, 1,
                BLOCK, 1, 1,
                0,
                None,
                params,
                None,
            ),
            "cuLaunchKernel",
        )
        self.check(self.call(self.cu_sync, "cuCtxSynchronize"), "cuCtxSynchronize")
        elapsed = time.perf_counter() - started
        self.launch_count += 1
        if elapsed > MAX_CASE_SECONDS:
            raise Stop("individual GPU run exceeded 5s", elapsed_s=round(elapsed, 6))
        return elapsed

    def download(self, ptr, nbytes):
        host = ctypes.create_string_buffer(nbytes)
        self.check(self.call(self.cu_d2h, "DtoH", ctypes.cast(host, ctypes.c_void_p), ptr, nbytes), "DtoH")
        return host.raw

    def close(self):
        errors = []
        if self.module is not None:
            rc = self.call(self.cu_unload, "cuModuleUnload", self.module)
            if rc != 0:
                errors.append({"where": "cuModuleUnload", "result": rc, "detail": self.error_text(rc)})
            self.module = None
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


def host_bytes(kind, x, w, b, m, k):
    return len(x) + len(w) + (b * m * 8)


def run_case(session, qualify, name, kind, x, w, b, m, k, *, reference=None, reuse=False):
    qualify.require_weights(kind, w)
    for value in x:
        qualify.i8_byte(value)
    qualify.check_len("activations", b, k, len(x))
    qualify.check_len("weights", m, k, len(w))
    if k > (2**63 - 1) // 256:
        raise qualify.Overflow()
    cpu = qualify.gemm(kind, x, w, b, m, k, k)
    cpu_blob = qualify.i64le(cpu)
    needed = host_bytes(kind, x, w, b, m, k)
    session.refuse_oversize(needed)
    record = {
        "name": name,
        "kind": kind,
        "B": b,
        "M": m,
        "K": k,
        "kernel": "gemm_i64_unpacked",
        "packed": False,
        "x_sha256": qualify.sha256(qualify.i8_bytes(x)),
        "w_sha256": qualify.sha256(qualify.i8_bytes(w)),
        "cpu_y_sha256": qualify.sha256(cpu_blob),
        "cpu_output": cpu if len(cpu) <= 40 else None,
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
            "reason": "zero B or M produces an empty result with no multiply",
            "device_bytes": 0,
            "gpu_y_sha256": qualify.sha256(b""),
            "gpu_output": [],
            "byte_match": cpu_blob == b"",
            "elapsed_s": 0.0,
        })
        return record
    x_bytes = qualify.i8_bytes(x)
    w_bytes = qualify.i8_bytes(w)
    y_bytes = b * m * 8
    dx = dw = dy = None
    dx_n = dw_n = dy_n = 0
    try:
        if not reuse:
            dx, dx_n = session.upload(x_bytes, f"{name}.x")
            dw, dw_n = session.upload(w_bytes, f"{name}.w")
        else:
            dx, dx_n = session.upload(x_bytes, f"{name}.x")
            dw, dw_n = reuse
        dy = session.alloc(y_bytes, f"{name}.y")
        dy_n = y_bytes
        elapsed = session.launch(dx, dw, dy, b, m, k)
        gpu_blob = session.download(dy, y_bytes)
    finally:
        if dy is not None:
            session.free(dy, dy_n)
        if not reuse:
            if dw is not None:
                session.free(dw, dw_n)
            if dx is not None:
                session.free(dx, dx_n)
        elif dx is not None:
            session.free(dx, dx_n)
    record.update({
        "kernel_launched": True,
        "device_bytes": dx_n + dw_n + dy_n,
        "weights_reused": bool(reuse),
        "gpu_y_sha256": qualify.sha256(gpu_blob),
        "gpu_output": i64_list(gpu_blob) if b * m <= 40 else None,
        "byte_match": gpu_blob == cpu_blob,
        "elapsed_s": round(elapsed, 6),
    })
    safe = name.replace("/", "-")
    (OUT / "cases").mkdir(parents=True, exist_ok=True)
    (OUT / "cases" / f"{safe}.i64le").write_bytes(gpu_blob)
    return record


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "gemm_i64_unpacked.ptx").write_text(PTX, encoding="utf-8")
    qualify = load_qualify()
    started = now_chicago()
    temp_before, telemetry, query_before = temperature(qualify)
    since = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    journal_before = journal_since(qualify, since)
    receipt = {
        "task": 539,
        "comment": 2629,
        "block": "B",
        "kernel": "gemm_i64_unpacked",
        "packed_production_kernel": False,
        "started_at": started,
        "temperature_c_before": temp_before,
        "telemetry_before": telemetry,
        "opt_in": True,
        "caps": {
            "max_device_bytes": MAX_DEVICE_BYTES,
            "max_case_seconds": MAX_CASE_SECONDS,
            "max_total_seconds": MAX_TOTAL_SECONDS,
            "max_temp_c": MAX_TEMP_C,
        },
    }
    if not telemetry or temp_before is None:
        receipt.update({"result": "stop", "reason": "telemetry unavailable", "kernel_launched": False})
        (OUT / "gpu-ptx.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({"result": "stop", "reason": "telemetry unavailable"}))
        return 3
    if temp_before >= MAX_TEMP_C:
        receipt.update({"result": "stop", "reason": "temperature at or above 75C", "kernel_launched": False})
        (OUT / "gpu-ptx.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({"result": "stop", "reason": "temperature"}))
        return 3

    # Host gates that must not touch the device.
    session = Session(qualify)
    host_gates = []
    try:
        qualify.gemm("ternary", [1], [2], 1, 1, 1, 1)
        host_gates.append({"name": "invalid-weight", "result": "unexpected-success"})
    except qualify.InvalidWeight as exc:
        host_gates.append({"name": "invalid-weight", "result": exc.code, "launch_count": session.launch_count})
    try:
        session.refuse_oversize(MAX_DEVICE_BYTES + 1)
        host_gates.append({"name": "oversize", "result": "unexpected-success"})
    except qualify.ResourceLimit as exc:
        host_gates.append({"name": "oversize", "result": exc.code, "alloc_count": session.alloc_count})
    try:
        qualify.gemm("ternary", [1], [1, 0, -1], 0, 1, 3, 3)
        host_gates.append({"name": "inconsistent-zero", "result": "unexpected-success"})
    except qualify.LengthMismatch as exc:
        host_gates.append({"name": "inconsistent-zero", "result": exc.code})

    device = None
    cases = []
    close_errors = []
    status = "pass"
    reason = ""
    try:
        device = session.open_device()
        x, ternary, pentary = qualify.e01_fixtures()
        plan = [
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
        for name, kind, xv, wv, b, m, k in plan:
            temp, ok, _query = temperature(qualify)
            if not ok or temp is None:
                raise Stop("telemetry unavailable", case=name)
            if temp >= MAX_TEMP_C:
                raise Stop("temperature at or above 75C", case=name, temperature_c=temp)
            ref = qualify.CHAT_REFERENCE.get(name)
            cases.append(run_case(session, qualify, name, kind, xv, wv, b, m, k, reference=ref))
            if not cases[-1]["byte_match"]:
                status = "mismatch"

        tail_w = [1, -1, 0, 1, -1, 0, 1]
        tail_x = [-128, 127, -1, 0, 1, 126, -127]
        packed = qualify.pack_row("ternary", tail_w)
        logical, padding = qualify.unpack_row("ternary", packed, 7)
        if logical != tail_w or padding != [0, 0, 0]:
            raise RuntimeError("canonical tail unpack failed on the host")
        logical_case = run_case(session, qualify, "canonical_logical_k7", "ternary", tail_x, tail_w, 1, 1, 7)
        padded_case = run_case(
            session, qualify, "canonical_padded_k10", "ternary",
            tail_x + [0, 0, 0], logical + padding, 1, 1, 10,
        )
        logical_case["packed_bytes"] = packed.hex()
        logical_case["padding"] = padding
        padded_case["matches_logical_cpu"] = padded_case["cpu_y_sha256"] == logical_case["cpu_y_sha256"]
        cases.extend((logical_case, padded_case))
        if not logical_case["byte_match"] or not padded_case["byte_match"] or not padded_case["matches_logical_cpu"]:
            status = "mismatch"

        # Functional reuse: one weight upload, two launches. Not a timing claim.
        ref = qualify.CHAT_REFERENCE["ternary_example"]
        xv = [10, -20, 30, 127]
        wv = [1, -1, 0, 1, -1, -1, 1, 0]
        w_ptr, w_n = session.upload(qualify.i8_bytes(wv), "reuse.w")
        try:
            first = run_case(session, qualify, "reuse_first", "ternary", xv, wv, 1, 2, 4, reference=ref, reuse=(w_ptr, w_n))
            second = run_case(session, qualify, "reuse_second", "ternary", xv, wv, 1, 2, 4, reference=ref, reuse=(w_ptr, w_n))
        finally:
            session.free(w_ptr, w_n)
        first["weights_uploaded_once"] = True
        second["weights_uploaded_once"] = True
        second["matches_first_gpu"] = first.get("gpu_y_sha256") == second.get("gpu_y_sha256")
        cases.extend((first, second))
        if not first["byte_match"] or not second["byte_match"] or not second["matches_first_gpu"]:
            status = "mismatch"
    except Stop as exc:
        status = "stop"
        reason = exc.reason
        receipt["stop"] = {"reason": exc.reason, **exc.fields}
    except CudaFail as exc:
        status = "cuda-error"
        reason = str(exc)
        receipt["cuda_error"] = {"where": exc.where, "code": exc.code, "detail": exc.detail}
    except Exception as exc:
        status = "error"
        reason = f"{type(exc).__name__}: {exc}"
    finally:
        try:
            close_errors = session.close()
        except Exception as exc:
            close_errors.append({"where": "close", "detail": str(exc)})
    temp_after, telemetry_after, query_after = temperature(qualify)
    journal_after = journal_since(qualify, since)
    new_lines = []
    before_set = set((journal_before.get("stdout") or "").splitlines())
    for line in (journal_after.get("stdout") or "").splitlines():
        if line not in before_set:
            new_lines.append(line)
    unsafe = [line for line in new_lines if bad_kernel_line(line)]
    if unsafe and status == "pass":
        status = "stop"
        reason = "new Xid, PCIe, or ACPI error"
    mismatches = [case["name"] for case in cases if not case.get("byte_match")]
    receipt.update({
        "result": status,
        "reason": reason,
        "device": device,
        "jit": session.jit,
        "ptx_sha256": qualify.sha256(PTX.encode()),
        "host_gates": host_gates,
        "cases": cases,
        "mismatches": mismatches,
        "launch_count": session.launch_count,
        "alloc_count": session.alloc_count,
        "peak_device_bytes": session.peak_bytes,
        "live_device_bytes_after_close": session.live_bytes,
        "close_errors": close_errors,
        "driver_calls": session.calls,
        "temperature_c_after": temp_after,
        "telemetry_after": telemetry_after,
        "nvidia_before_csv": (query_before["csv"]["stdout"] or "").strip(),
        "nvidia_after_csv": (query_after["csv"]["stdout"] or "").strip(),
        "journal_new_lines": new_lines,
        "journal_unsafe_lines": unsafe,
        "gpu_window_s": round(session.elapsed(), 6) if session.started else 0.0,
        "finished_at": now_chicago(),
        "speedup_claim": False,
    })
    (OUT / "gpu-ptx.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "result": status,
        "reason": reason,
        "cases": len(cases),
        "mismatches": mismatches,
        "launches": session.launch_count,
        "peak": session.peak_bytes,
        "jit": session.jit.get("result"),
        "gpu_window_s": receipt["gpu_window_s"],
    }))
    if status == "pass" and not mismatches and not unsafe and not close_errors:
        return 0
    if status == "cuda-error":
        return 2
    if status == "stop":
        return 3
    return 1


if __name__ == "__main__":
    sys.exit(main())
