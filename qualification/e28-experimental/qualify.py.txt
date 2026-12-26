#!/usr/bin/env python3
"""E28 scratch qualification harness for Vikunja #539 comment #2601.

Independent of the Computing repository. Stdlib only. CPU oracle and
fixture checks run with no CUDA. The GPU path fail-closes: it never
launches a kernel, never installs a library, and never reports a CPU
result as a GPU result.

Baseline consulted read-only:
  28b1fd9e7b74579038af2fa2d5025217b63feaae
Contract transcribed from P08, P09, P10, P13, src/kernel.rs,
src/codec.rs, src/contract.rs, tests/oracle.rs, and
prototype/bitnet/examples/projections.rs at that commit.
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import datetime as dt
import hashlib
import json
import math
import os
import platform
import subprocess
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

BASELINE = "28b1fd9e7b74579038af2fa2d5025217b63feaae"
SCRATCH_ROOT = Path("/home/alex/e28-scratch-539").resolve()
REPO_ROOT = Path("/home/alex/smartresponse/computing").resolve()
MASK64 = (1 << 64) - 1
USIZE_MAX = (1 << 64) - 1
I64_MIN = -(1 << 63)
I64_MAX = (1 << 63) - 1
MAX_DEVICE_BYTES = 64 * 1024 * 1024
MAX_CASE_SECONDS = 5
MAX_TOTAL_SECONDS = 60
MAX_TEMP_C = 75.0
TERNARY_VALUES = (-1, 0, 1)
PENTARY_VALUES = (-2, -1, 0, 1, 2)
E01_SEED = 0x853C49E6748FEA9B
PROJECTION_SEED = 20_261_220
PENTARY_PROPOSAL_SEED = 20_261_223
PENTARY_PROPOSAL_NAME = "e29-pentary-proposal-v0"
CHICAGO = ZoneInfo("America/Chicago")

# Published by docs/benchmarks/e04-projections-20261220.json at BASELINE.
# Input hashes are re-derived here. oracle_i64_le is cited, not recomputed.
PUBLISHED_PROJECTIONS = {
    (1024, 1024): {
        "weights": "3c7bde73e6d31d2cfb7868f91abee0a8140756e9c033c8d6ecc19203d9592c2c",
        "activations": "5fcfda874a24ff480b68b9c9cfd12722e340192cc4db60118b3ebb1112392441",
        "oracle_i64_le_prior_receipt": "e1ffbd7090f1bec49d4bb012e75b804bc0bbef516128784046aa3a0b809836a1",
    },
    (6912, 2560): {
        "weights": "b8eabac9e8428b8eeaf90a7683be9164b8fcb207c116cd8c00106395f5d51bfc",
        "activations": "af4a31ebd7cd21e97fd7903ca2a7f18aa733f54379b928b2888d6aeccaeb61cb",
        "oracle_i64_le_prior_receipt": "7923859413b73d8e36aaad1914234ca15c0c6e713c92930607623b94059a8fb4",
    },
    (2560, 6912): {
        "weights": "b8eabac9e8428b8eeaf90a7683be9164b8fcb207c116cd8c00106395f5d51bfc",
        "activations": "5ed2370226c506d233113272a9ad3f4cc2b74182105ba99367c46d1788e788d4",
        "oracle_i64_le_prior_receipt": "0283137bae74814e200fe06dc437ef66bd6229cd11a2c1ad0d1f093c049ee824",
    },
    (2560, 2560): {
        "weights": "c1859e8eae8e0a6f91268b423695d486516ebf61829d49523930ec72987d8bf5",
        "activations": "44c645a9fe45537a9fb5da3fe94a08a05555f36bfd583c4bf9fbcde8039ac3dd",
        "oracle_i64_le_prior_receipt": "ffddc200bc73cfb3e193648e89803f589befa8264c4651e39952b87472840ac3",
    },
}

# Comment #2601 independent CPU reference. Outputs are the contract values.
CHAT_REFERENCE = {
    "ternary_example": {
        "x": "e76cf6a198814cac7c012cacd95cbf679207f38f5426ab5206cf15bfa3b9a351",
        "w": "f51889ce2125a02c2fb7ffa62e501f5064b58944504e1e6464e439d3fafcec7e",
        "y": "c684e89b05e7006741978aaa987b4d88d0302adb6a1e21726b112eed40139eee",
        "output": [157, 40],
    },
    "pentary_extreme": {
        "x": "4a82f1ad667e75f45bb2df3f17afb4895ba697c590a1528cdafa7e94cc3f4da4",
        "w": "71961359a6a9844ec4aa94e60fa26011d30e81ae344475709e9398a16b01038b",
        "y": "99180bbe3268562a380838e870a57c4a17511db7a1a5ac9d37a164735a03bb85",
        "output": [506],
    },
    "E01_seed_ternary": {
        "x": "b99e75c115274e7f303120cc78aed11d207bbcab283256bb03645eb8b069c49e",
        "w": "71fe2e249ab6b0bec72798f80b3f2bae5b25044726c132b1b8b01f93d3291aa9",
        "y": "6de2487af3dab251075d4b30620a1bae0a81813e1e3e550f1da6e7b8200149ed",
        "output": [
            39, -233, -196, -107, 431, 345, -390, 631, 344, -159, 413, -323, 9,
            -128, 186, 160, -441, -51, 193, 52, 41, -402, -19, 217, 379, 313,
            133, -319, 28, 63, 638, -148, 711, 66, -649,
        ],
    },
    "E01_seed_pentary": {
        "x": "b99e75c115274e7f303120cc78aed11d207bbcab283256bb03645eb8b069c49e",
        "w": "5ceef077bc33beebe5a5083ad5b98da8cb458d5bf78d726b2aad1ffc4d2ec7a0",
        "y": "0268fb627058429fc772c64682ecc8dde0410cf10e43ad43c7e6d64a5a625888",
        "output": [
            -83, -570, -680, 66, 310, -1169, -922, -735, -289, -322, 175, -1718,
            956, -233, 852, -460, -285, -570, 1546, 575, -376, -682, -218,
            -1250, -292, -10, 187, -1050, -580, -243, 87, 228, -149, 165, 257,
        ],
    },
    "zero_k": {
        "x": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        "w": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        "y": "17b0761f87b081d5cf10757ccc89f12be355c70e2e29df288b65b30710dcbcd1",
        "output": [0, 0, 0, 0, 0, 0],
    },
    "zero_b": {
        "x": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        "w": "e38a2c27e798f1308ef11a4f35a696994e7485e388645ec022bde286d940f772",
        "y": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        "output": [],
    },
    "zero_m": {
        "x": "3774fed6f81e6d77fb664109f8ac3e35088e89722c6c8747166afe631cfcf43a",
        "w": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        "y": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        "output": [],
    },
}


class ContractError(Exception):
    code = "ContractError"

    def __init__(self, **fields):
        self.fields = fields
        super().__init__(self.code)

    def as_dict(self):
        body = {"error": self.code}
        body.update(self.fields)
        return body


class InvalidWeight(ContractError):
    code = "InvalidWeight"


class InvalidActivation(ContractError):
    code = "InvalidActivation"


class InvalidCode(ContractError):
    code = "InvalidCode"


class NonCanonicalTail(ContractError):
    code = "NonCanonicalTail"


class LengthMismatch(ContractError):
    code = "LengthMismatch"


class InnerDimensionMismatch(ContractError):
    code = "InnerDimensionMismatch"


class Overflow(ContractError):
    code = "Overflow"


class ShapeOverflow(ContractError):
    code = "ShapeOverflow"


class InvalidScale(ContractError):
    code = "InvalidScale"


class ResourceLimit(ContractError):
    code = "ResourceLimit"


class UnknownFormat(ContractError):
    code = "UnknownFormat"


class UnsupportedBackend(ContractError):
    code = "UnsupportedBackend"


def now_chicago():
    return dt.datetime.now(CHICAGO).isoformat(timespec="microseconds")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def guard(path: Path) -> Path:
    path = path.resolve()
    if path == REPO_ROOT or REPO_ROOT in path.parents:
        raise SystemExit("refusing to write inside the computing checkout")
    if path != SCRATCH_ROOT and SCRATCH_ROOT not in path.parents:
        raise SystemExit("refusing to write outside /home/alex/e28-scratch-539")
    return path


def write_bytes(path: Path, data: bytes) -> None:
    path = guard(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def write_json(path: Path, obj) -> None:
    write_bytes(path, (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode())


def checked_mul_usize(a: int, b: int) -> int:
    if isinstance(a, bool) or isinstance(b, bool):
        raise ShapeOverflow(rows=a, cols=b)
    if not isinstance(a, int) or not isinstance(b, int) or a < 0 or b < 0:
        raise ShapeOverflow(rows=a, cols=b)
    if a > USIZE_MAX or b > USIZE_MAX or (a and b > USIZE_MAX // a):
        raise ShapeOverflow(rows=a, cols=b)
    return a * b


def check_len(what: str, rows: int, cols: int, length: int) -> None:
    expected = checked_mul_usize(rows, cols)
    if length != expected:
        raise LengthMismatch(what=what, expected=expected, actual=length)


def i8_byte(value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < -128 or value > 127:
        raise InvalidActivation(value=value)
    return value & 0xFF


def i8_bytes(values) -> bytes:
    return bytes(i8_byte(v) for v in values)


def require_weights(kind: str, values) -> None:
    allowed = TERNARY_VALUES if kind == "ternary" else PENTARY_VALUES
    if kind not in ("ternary", "pentary"):
        raise UnknownFormat(format=kind)
    for value in values:
        if isinstance(value, bool) or not isinstance(value, int) or value not in allowed:
            raise InvalidWeight(kind=kind, value=value)


def fits_i64(value: int) -> bool:
    return I64_MIN <= value <= I64_MAX


def checked_mul_i64(a: int, b: int) -> int:
    product = a * b
    if not fits_i64(product):
        raise Overflow()
    return product


def checked_add_i64(a: int, b: int) -> int:
    total = a + b
    if not fits_i64(total):
        raise Overflow()
    return total


def gemm(kind: str, x, w, b: int, m: int, k_x: int, k_w: int) -> list:
    """Exact Y[b, m] = sum_k X[b, k] * W[m, k]. Raises before returning partial Y."""
    check_len("activations", b, k_x, len(x))
    check_len("weights", m, k_w, len(w))
    for value in x:
        i8_byte(value)
    require_weights(kind, w)
    if k_x != k_w:
        raise InnerDimensionMismatch(activations_k=k_x, weights_k=k_w)
    out_len = checked_mul_usize(b, m)
    if b == 0 or m == 0:
        return []
    if k_x == 0:
        return [0] * out_len
    y = []
    for bi in range(b):
        x_row = x[bi * k_x:(bi + 1) * k_x]
        for mi in range(m):
            acc = 0
            w_row = w[mi * k_x:(mi + 1) * k_x]
            for xi, wi in zip(x_row, w_row):
                acc = checked_add_i64(acc, checked_mul_i64(xi, wi))
            y.append(acc)
    if len(y) != out_len:
        raise Overflow()
    return y


def gemm_wide(kind: str, x, w, b: int, m: int, k: int) -> list:
    """Second accumulator, Python ints narrowed only at the end."""
    check_len("activations", b, k, len(x))
    check_len("weights", m, k, len(w))
    if b == 0 or m == 0:
        return []
    y = []
    for bi in range(b):
        for mi in range(m):
            acc = 0
            for ki in range(k):
                acc += x[bi * k + ki] * w[mi * k + ki]
            if not fits_i64(acc):
                raise Overflow()
            y.append(acc)
    return y


def i64le(values) -> bytes:
    return b"".join(int(v).to_bytes(8, "little", signed=True) for v in values)


def pack_digits(digits, base: int) -> int:
    code = 0
    place = 1
    for digit in digits:
        code += digit * place
        place *= base
    return code


def unpack_digits(code: int, base: int, count: int) -> list:
    digits = []
    rest = code
    for _ in range(count):
        digits.append(rest % base)
        rest //= base
    return digits


def pack_row(kind: str, weights) -> bytes:
    require_weights(kind, weights)
    if kind == "ternary":
        group, base, zero_digit, max_code = 5, 3, 1, 242
    else:
        group, base, zero_digit, max_code = 3, 5, 2, 124
    payload = bytearray()
    offset = 1 if kind == "ternary" else 2
    for start in range(0, len(weights), group):
        chunk = list(weights[start:start + group])
        digits = [w + offset for w in chunk]
        digits.extend([zero_digit] * (group - len(chunk)))
        code = pack_digits(digits, base)
        if code > max_code:
            raise InvalidCode(codec=kind, code=code, max_valid=max_code)
        payload.append(code)
    return bytes(payload)


def unpack_row(kind: str, payload: bytes, k: int):
    if kind == "ternary":
        group, base, zero_digit, max_code, codec = 5, 3, 1, 242, "ternary-base3"
        offset = 1
    else:
        group, base, zero_digit, max_code, codec = 3, 5, 2, 124, "pentary-base5"
        offset = 2
    expected = 0 if k == 0 else (k + group - 1) // group
    if len(payload) != expected:
        raise LengthMismatch(what="packed-row", expected=expected, actual=len(payload))
    logical = []
    padding = []
    for index, code in enumerate(payload):
        if code > max_code:
            raise InvalidCode(codec=codec, code=code, max_valid=max_code)
        digits = unpack_digits(code, base, group)
        start = index * group
        for slot, digit in enumerate(digits):
            value = digit - offset
            position = start + slot
            if position < k:
                logical.append(value)
            else:
                if digit != zero_digit:
                    raise NonCanonicalTail(kind=kind, byte_index=index, digit_index=slot, digit=digit)
                padding.append(value)
    return logical, padding


def group_partials(x, w, g: int) -> list:
    if g <= 0:
        raise InvalidScale(reason="group size 0")
    if len(x) != len(w):
        raise LengthMismatch(what="group", expected=len(w), actual=len(x))
    partials = []
    for start in range(0, len(x), g):
        acc = 0
        for xi, wi in zip(x[start:start + g], w[start:start + g]):
            acc = checked_add_i64(acc, checked_mul_i64(xi, wi))
        partials.append(acc)
    return partials


def validate_scale(value) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or isinstance(value, bool):
        raise InvalidScale(value=str(value))
    number = float(value)
    if not math.isfinite(number) or number <= 0.0:
        raise InvalidScale(value=str(value))


def accept_format(name: str) -> None:
    allowed = {
        "computing.ternary.base3.rowwise.v1",
        "computing.pentary.base5.rowwise.v1",
    }
    if name not in allowed:
        raise UnknownFormat(format=name)


def logical_bytes(b: int, m: int, k: int) -> int:
    return checked_mul_usize(b, k) + checked_mul_usize(m, k) + checked_mul_usize(checked_mul_usize(b, m), 8)


def enforce_cap(nbytes: int, cap: int) -> None:
    if nbytes > cap:
        raise ResourceLimit(requested=nbytes, cap=cap)


def xorshift64star(state: int):
    s = state & MASK64
    s ^= s >> 12
    s ^= (s << 25) & MASK64
    s ^= s >> 27
    produced = (s * 0x2545F4914F6CDD1D) & MASK64
    return s, produced


def e01_fixtures():
    state = E01_SEED
    x = []
    for _ in range(7 * 33):
        state, n = xorshift64star(state)
        x.append((n % 256) - 128)
    ternary = []
    for _ in range(5 * 33):
        state, n = xorshift64star(state)
        ternary.append(TERNARY_VALUES[n % 3])
    pentary = []
    for _ in range(5 * 33):
        state, n = xorshift64star(state)
        pentary.append(PENTARY_VALUES[n % 5])
    return x, ternary, pentary


def projection_byte(state: int):
    """projections.rs sample(): xorshift64, return the low byte of the state."""
    s = state & MASK64
    s ^= (s << 13) & MASK64
    s ^= s >> 7
    s ^= (s << 17) & MASK64
    return s, s & 0xFF


def projection_ternary(rows: int, cols: int, batch: int = 4, seed: int = PROJECTION_SEED):
    state = seed
    weights = bytearray(rows * cols)
    zeros = 0
    for i in range(rows * cols):
        state, raw = projection_byte(state)
        weight = (raw % 3) - 1
        if weight == 0:
            zeros += 1
        weights[i] = weight & 0xFF
    activations = bytearray(batch * cols)
    for i in range(batch * cols):
        state, raw = projection_byte(state)
        activations[i] = raw
    return bytes(weights), bytes(activations), zeros


def projection_pentary_proposal(rows: int, cols: int, batch: int = 4, seed: int = PENTARY_PROPOSAL_SEED):
    """Independent proposal. Not the projections.rs ternary stream and not a prior baseline.

    Weights use rejection sampling so each of {-2,-1,0,1,2} is uniform:
    discard raw byte 255, then (byte % 5) - 2. Activations are the following
    raw bytes, interpreted as i8. Seed 20261223 is not a P09 registered seed.
    """
    state = seed
    weights = bytearray(rows * cols)
    draws = 0
    rejects = 0
    produced = 0
    while produced < rows * cols:
        state, raw = projection_byte(state)
        draws += 1
        if raw == 255:
            rejects += 1
            continue
        weight = (raw % 5) - 2
        weights[produced] = weight & 0xFF
        produced += 1
    activations = bytearray(batch * cols)
    for i in range(batch * cols):
        state, raw = projection_byte(state)
        activations[i] = raw
    return bytes(weights), bytes(activations), {"draws": draws, "rejects": rejects}


def gpu_decision(*, opt_in, backend, nbytes, temp_c, telemetry_ok, new_xid, elapsed_s, total_s):
    if not opt_in:
        return "blocked", "explicit opt-in required"
    if not telemetry_ok or temp_c is None:
        return "stop", "telemetry unavailable"
    if temp_c >= MAX_TEMP_C:
        return "stop", "temperature at or above 75C"
    if new_xid:
        return "stop", "new Xid, PCIe, or ACPI error"
    if nbytes > MAX_DEVICE_BYTES:
        return "stop", "device allocation above 64 MiB"
    if elapsed_s > MAX_CASE_SECONDS:
        return "stop", "individual run longer than 5s"
    if total_s > MAX_TOTAL_SECONDS:
        return "stop", "total GPU test longer than 60s"
    if not backend:
        return "blocked", "no admitted compute backend installed"
    if backend != "exact-i64":
        return "unsupported", "installed backend cannot represent exact i64 ternary/pentary"
    return "run", "exact backend admitted"


def probe_compute_libraries():
    found = []
    for name in ("cublas", "cudart", "nvrtc", "nvJitLink"):
        located = ctypes.util.find_library(name)
        if located:
            found.append({"name": name, "path": located})
    roots = (
        Path("/usr/lib/x86_64-linux-gnu"),
        Path("/lib/x86_64-linux-gnu"),
        Path("/usr/local/cuda/lib64"),
        Path("/usr/lib/cuda"),
    )
    patterns = ("libcublas.so*", "libcudart.so*", "libnvrtc.so*")
    files = []
    for root in roots:
        if not root.is_dir():
            continue
        for pattern in patterns:
            files.extend(str(p) for p in sorted(root.glob(pattern)))
    return {"find_library": found, "files": files}


def run_cmd(argv, timeout):
    started = time.perf_counter()
    try:
        completed = subprocess.run(
            argv,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        return {
            "argv": argv,
            "timeout": True,
            "returncode": None,
            "stdout": exc.stdout or "",
            "stderr": exc.stderr or "",
            "seconds": round(time.perf_counter() - started, 6),
        }
    return {
        "argv": argv,
        "timeout": False,
        "returncode": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
        "seconds": round(time.perf_counter() - started, 6),
    }


def nvidia_query():
    query = (
        "name,pci.bus_id,pci.device_id,driver_version,compute_cap,"
        "memory.total,memory.free,memory.used,temperature.gpu,power.draw,"
        "utilization.gpu,persistence_mode,pstate,clocks.sm,clocks.mem"
    )
    csv = run_cmd(
        ["nvidia-smi", f"--query-gpu={query}", "--format=csv,noheader"],
        10,
    )
    table = run_cmd(["nvidia-smi"], 10)
    return {"csv": csv, "table": table}


def parse_temp(csv_stdout: str):
    line = (csv_stdout or "").strip().splitlines()
    if not line:
        return None
    parts = [p.strip() for p in line[0].split(",")]
    # temperature.gpu is the 9th field in nvidia_query().
    if len(parts) < 9:
        return None
    token = parts[8].split()[0]
    try:
        return float(token)
    except ValueError:
        return None


def journal_excerpt():
    return run_cmd(
        [
            "journalctl", "-k", "-b", "--no-pager", "-o", "short-iso",
            "-g", "Xid|NVRM|AER|D3cold",
        ],
        20,
    )


def cuda_driver_probe():
    """Load libcuda, read device attributes, create and destroy one context.

    No cuMemAlloc, no module load, and no kernel launch.
    """
    report = {"loaded": False, "context_created": False, "calls": []}
    try:
        lib = ctypes.CDLL("libcuda.so.1")
    except OSError as exc:
        report["error"] = f"libcuda load failed: {exc}"
        return report
    report["loaded"] = True

    def bind(name, argtypes):
        fn = getattr(lib, name, None)
        if fn is None:
            report["calls"].append({"name": name, "result": "missing-symbol"})
            return None
        fn.restype = ctypes.c_int
        fn.argtypes = argtypes
        return fn

    def call(fn, name, *args):
        if fn is None:
            return None
        rc = int(fn(*args))
        report["calls"].append({"name": name, "result": rc})
        return rc

    cu_init = bind("cuInit", [ctypes.c_uint])
    if call(cu_init, "cuInit", 0) != 0:
        return report
    count = ctypes.c_int()
    cu_count = bind("cuDeviceGetCount", [ctypes.POINTER(ctypes.c_int)])
    if call(cu_count, "cuDeviceGetCount", ctypes.byref(count)) != 0:
        return report
    report["device_count"] = count.value
    if count.value < 1:
        return report
    device = ctypes.c_int()
    cu_get = bind("cuDeviceGet", [ctypes.POINTER(ctypes.c_int), ctypes.c_int])
    if call(cu_get, "cuDeviceGet", ctypes.byref(device), 0) != 0:
        return report
    name = ctypes.create_string_buffer(128)
    cu_name = bind("cuDeviceGetName", [ctypes.c_char_p, ctypes.c_int, ctypes.c_int])
    call(cu_name, "cuDeviceGetName", name, 128, device)
    report["name"] = name.value.decode(errors="replace")
    major = ctypes.c_int()
    minor = ctypes.c_int()
    cu_attr = bind(
        "cuDeviceGetAttribute",
        [ctypes.POINTER(ctypes.c_int), ctypes.c_int, ctypes.c_int],
    )
    call(cu_attr, "cuDeviceGetAttribute(major)", ctypes.byref(major), 75, device)
    call(cu_attr, "cuDeviceGetAttribute(minor)", ctypes.byref(minor), 76, device)
    report["compute_capability"] = [major.value, minor.value]
    total = ctypes.c_size_t()
    symbol = "cuDeviceTotalMem_v2" if hasattr(lib, "cuDeviceTotalMem_v2") else "cuDeviceTotalMem"
    cu_mem = bind(symbol, [ctypes.POINTER(ctypes.c_size_t), ctypes.c_int])
    call(cu_mem, symbol, ctypes.byref(total), device)
    report["total_bytes"] = int(total.value)
    ctx = ctypes.c_void_p()
    create_name = "cuCtxCreate_v2" if hasattr(lib, "cuCtxCreate_v2") else "cuCtxCreate"
    cu_create = bind(
        create_name,
        [ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint, ctypes.c_int],
    )
    if call(cu_create, create_name, ctypes.byref(ctx), 0, device) != 0:
        return report
    report["context_created"] = True
    try:
        free = ctypes.c_size_t()
        ctx_total = ctypes.c_size_t()
        info_name = "cuMemGetInfo_v2" if hasattr(lib, "cuMemGetInfo_v2") else "cuMemGetInfo"
        cu_info = bind(
            info_name,
            [ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)],
        )
        call(cu_info, info_name, ctypes.byref(free), ctypes.byref(ctx_total))
        report["free_bytes"] = int(free.value)
        report["context_total_bytes"] = int(ctx_total.value)
    finally:
        destroy_name = "cuCtxDestroy_v2" if hasattr(lib, "cuCtxDestroy_v2") else "cuCtxDestroy"
        cu_destroy = bind(destroy_name, [ctypes.c_void_p])
        call(cu_destroy, destroy_name, ctx)
        report["context_destroyed"] = True
    return report


def case_record(name, kind, b, m, k, x, w, y, phases):
    blob = i64le(y)
    return {
        "name": name,
        "kind": kind,
        "B": b,
        "M": m,
        "K": k,
        "x_sha256": sha256(i8_bytes(x)),
        "w_sha256": sha256(i8_bytes(w)),
        "y_sha256": sha256(blob),
        "y_i64le_len": len(blob),
        "output": y,
        "phases_ms": phases,
        "status": "pass",
    }


def time_case(name, kind, x, w, b, m, k):
    t0 = time.perf_counter()
    check_len("activations", b, k, len(x))
    check_len("weights", m, k, len(w))
    require_weights(kind, w)
    t1 = time.perf_counter()
    y = gemm(kind, x, w, b, m, k, k)
    y2 = gemm_wide(kind, x, w, b, m, k)
    if y != y2:
        raise AssertionError(f"{name} accumulators disagree")
    t2 = time.perf_counter()
    blob = i64le(y)
    t3 = time.perf_counter()
    digest = sha256(blob)
    t4 = time.perf_counter()
    phases = {
        "validate": round((t1 - t0) * 1000, 6),
        "oracle": round((t2 - t1) * 1000, 6),
        "serialize_i64le": round((t3 - t2) * 1000, 6),
        "hash": round((t4 - t3) * 1000, 6),
    }
    record = case_record(name, kind, b, m, k, x, w, y, phases)
    if record["y_sha256"] != digest:
        raise AssertionError("hash phase mismatch")
    return record


def expect_error(fn, code):
    try:
        fn()
    except ContractError as exc:
        if exc.code != code:
            raise AssertionError(f"wanted {code}, got {exc.code} {exc.fields}") from exc
        return exc
    raise AssertionError(f"wanted {code}, got success")


def run_selftest(out_dir: Path):
    started = now_chicago()
    t0 = time.perf_counter()
    cases = []
    marker = out_dir / "SELFTEST_PASS"
    if marker.exists():
        marker.unlink()

    x = [10, -20, 30, 127]
    w = [1, -1, 0, 1, -1, -1, 1, 0]
    cases.append(time_case("ternary_example", "ternary", x, w, 1, 2, 4))

    x = [-128, 127, -1, 1]
    w = [-2, 2, 2, -2]
    cases.append(time_case("pentary_extreme", "pentary", x, w, 1, 1, 4))

    e01_x, e01_t, e01_p = e01_fixtures()
    cases.append(time_case("E01_seed_ternary", "ternary", e01_x, e01_t, 7, 5, 33))
    cases.append(time_case("E01_seed_pentary", "pentary", e01_x, e01_p, 7, 5, 33))

    cases.append(time_case("zero_k", "ternary", [], [], 2, 3, 0))
    cases.append(time_case("zero_b", "ternary", [], [1, 0, -1, 1, 1, 1], 0, 2, 3))
    cases.append(time_case("zero_m", "pentary", [5, 6, 7], [], 1, 0, 3))

    for name, record in ((c["name"], c) for c in cases):
        ref = CHAT_REFERENCE[name]
        if record["x_sha256"] != ref["x"] or record["w_sha256"] != ref["w"] or record["y_sha256"] != ref["y"]:
            raise AssertionError(f"{name} hash mismatch vs comment 2601")
        if record["output"] != ref["output"]:
            raise AssertionError(f"{name} output mismatch vs comment 2601")

    g3x = [-128, 127, 0, 5, -6, 7]
    g3w = [1, -1, 1, 0, 1, -1]
    g3 = time_case("G3", "ternary", g3x, g3w, 2, 2, 3)
    if g3["output"] != [-255, 127, 18, -13]:
        raise AssertionError(g3["output"])
    cases.append(g3)

    partials = group_partials([10, -20, 30, -128, 127, 1], [2, -1, 0, 1, 2, -2], 3)
    if partials != [40, 124]:
        raise AssertionError(partials)
    scaled = 0.5 * (0.25 * 40 + 1.5 * 124)
    if scaled != 98.0:
        raise AssertionError(scaled)

    g5a = time_case("G5_ternary_127", "ternary", [127] * 640, [1] * 640, 1, 1, 640)
    g5b = time_case("G5_ternary_-128", "ternary", [-128] * 640, [-1] * 640, 1, 1, 640)
    g5c = time_case("G5_pentary_-128", "pentary", [-128] * 320, [-2] * 320, 1, 1, 320)
    if [g5a["output"], g5b["output"], g5c["output"]] != [[81280], [81920], [81920]]:
        raise AssertionError("G5")
    if 48768 in (81280, 81920):
        raise AssertionError("saturation sentinel collided")
    cases.extend((g5a, g5b, g5c))

    g6x = [
        -127, -98, -69, -40, -11, 18, 47,
        -110, -81, -52, -23, 6, 35, 64,
        -93, -64, -35, -6, 23, 52, 81,
    ]
    g6w = [
        1, 0, -1, 1, -1, 0, 1,
        0, 1, 1, -1, 0, -1, 1,
        -1, 1, 0, 0, 1, -1, -1,
        1, -1, 1, 0, -1, 1, 0,
        0, -1, -1, 1, 1, 0, -1,
    ]
    g6 = time_case("G6", "ternary", g6x, g6w, 3, 5, 7)
    expected_g6 = [
        -40, -98, -47, -69, 69,
        -23, -81, -64, -52, 52,
        -6, -64, -81, -35, 35,
    ]
    if g6["output"] != expected_g6:
        raise AssertionError(g6["output"])
    cases.append(g6)

    g7x = [-128, 127, -64, 63, -1, 0, 1, 32, -32, 100]
    g7w = [
        2, -2, 1, -1, 0, 2, -2, 1, -1, 2,
        -1, 1, 2, -2, 2, 0, -1, 1, -2, 0,
    ]
    g7 = time_case("G7", "pentary", g7x, g7w, 1, 2, 10)
    if g7["output"] != [-375, 94]:
        raise AssertionError(g7["output"])
    cases.append(g7)

    # K=1 exhaustive term range.
    for activation in range(-128, 128):
        for weight in TERNARY_VALUES:
            product = activation * weight
            if abs(product) > 128:
                raise AssertionError("ternary term bound")
            if gemm("ternary", [activation], [weight], 1, 1, 1, 1) != [product]:
                raise AssertionError("K=1 ternary")
        for weight in PENTARY_VALUES:
            product = activation * weight
            if abs(product) > 256:
                raise AssertionError("pentary term bound")
            if gemm("pentary", [activation], [weight], 1, 1, 1, 1) != [product]:
                raise AssertionError("K=1 pentary")
    if (-128) * (-2) != 256:
        raise AssertionError("i8::MIN pentary corner")

    # Codec exhaustive round trip and invalid codes.
    for code in range(243):
        weights = [d - 1 for d in unpack_digits(code, 3, 5)]
        if pack_digits([w + 1 for w in weights], 3) != code:
            raise AssertionError(code)
        logical, padding = unpack_row("ternary", bytes([code]), 5)
        if logical != weights or padding:
            raise AssertionError("ternary unpack")
    for code in range(243, 256):
        expect_error(lambda c=code: unpack_row("ternary", bytes([c]), 5), "InvalidCode")
    for code in range(125):
        weights = [d - 2 for d in unpack_digits(code, 5, 3)]
        logical, padding = unpack_row("pentary", bytes([code]), 3)
        if logical != weights or padding:
            raise AssertionError("pentary unpack")
    for code in range(125, 256):
        expect_error(lambda c=code: unpack_row("pentary", bytes([c]), 3), "InvalidCode")
    if pack_digits([1, 1, 1, 1, 1], 3) != 121 or pack_digits([2, 2, 2], 5) != 62:
        raise AssertionError("zero-weight codes")
    if pack_digits([2, 0, 0, 0, 0], 3) != 2 or pack_digits([0, 0, 0, 0, 2], 3) != 162:
        raise AssertionError("ternary digit order")
    if pack_digits([4, 0, 0], 5) != 4 or pack_digits([0, 0, 4], 5) != 100:
        raise AssertionError("pentary digit order")

    # Canonical tail: padding weights are zero and do not change the sum.
    tail_w = [1, -1, 0, 1, -1, 0, 1]
    tail_x = [-128, 127, -1, 0, 1, 126, -127]
    packed = pack_row("ternary", tail_w)
    logical, padding = unpack_row("ternary", packed, 7)
    if logical != tail_w or padding != [0, 0, 0]:
        raise AssertionError("ternary tail padding")
    real = gemm("ternary", tail_x, tail_w, 1, 1, 7, 7)[0]
    padded = gemm("ternary", tail_x + [0, 0, 0], logical + padding, 1, 1, 10, 10)[0]
    if real != padded:
        raise AssertionError("tail changed the sum")
    bad = bytes([packed[0], pack_digits([0, 1, 0, 0, 0], 3)])
    expect_error(lambda: unpack_row("ternary", bad, 6), "NonCanonicalTail")
    pent_w = [2, -1, 0, 1]
    pent_packed = pack_row("pentary", pent_w)
    logical, padding = unpack_row("pentary", pent_packed, 4)
    if logical != pent_w or padding != [0, 0]:
        raise AssertionError("pentary tail padding")

    # Fail-closed validation. None of these write an output file.
    partial = out_dir / "must-not-exist.i64le"
    expect_error(lambda: gemm("ternary", [1], [2], 1, 1, 1, 1), "InvalidWeight")
    expect_error(lambda: gemm("pentary", [1], [-3], 1, 1, 1, 1), "InvalidWeight")
    expect_error(lambda: gemm("ternary", [1, 2], [1, 0, -1], 1, 2, 3, 3), "LengthMismatch")
    expect_error(lambda: gemm("ternary", [1, 2, 3], [1, 0, -1, 1], 1, 1, 3, 4), "InnerDimensionMismatch")
    expect_error(lambda: gemm("ternary", [1], [], 0, 1, 3, 0), "LengthMismatch")
    expect_error(lambda: gemm("pentary", [], [1], 1, 0, 3, 0), "LengthMismatch")
    expect_error(lambda: checked_mul_usize(1 << 63, 4), "ShapeOverflow")
    expect_error(lambda: checked_add_i64(I64_MAX, 1), "Overflow")
    expect_error(lambda: validate_scale(0.0), "InvalidScale")
    expect_error(lambda: validate_scale(-1.0), "InvalidScale")
    expect_error(lambda: validate_scale(math.nan), "InvalidScale")
    expect_error(lambda: validate_scale(math.inf), "InvalidScale")
    expect_error(lambda: group_partials([1], [1], 0), "InvalidScale")
    expect_error(lambda: accept_format("guessed-v0"), "UnknownFormat")
    expect_error(lambda: enforce_cap(MAX_DEVICE_BYTES + 1, MAX_DEVICE_BYTES), "ResourceLimit")
    if partial.exists():
        raise AssertionError("partial output survived a validation error")

    # Policy matrix for block B. Synthetic inputs, no device work.
    samples = [
        (dict(opt_in=False, backend=None, nbytes=16, temp_c=40, telemetry_ok=True, new_xid=False, elapsed_s=0, total_s=0), "blocked"),
        (dict(opt_in=True, backend=None, nbytes=16, temp_c=40, telemetry_ok=True, new_xid=False, elapsed_s=0, total_s=0), "blocked"),
        (dict(opt_in=True, backend="cublas-f32", nbytes=16, temp_c=40, telemetry_ok=True, new_xid=False, elapsed_s=0, total_s=0), "unsupported"),
        (dict(opt_in=True, backend="exact-i64", nbytes=MAX_DEVICE_BYTES + 1, temp_c=40, telemetry_ok=True, new_xid=False, elapsed_s=0, total_s=0), "stop"),
        (dict(opt_in=True, backend="exact-i64", nbytes=16, temp_c=75, telemetry_ok=True, new_xid=False, elapsed_s=0, total_s=0), "stop"),
        (dict(opt_in=True, backend="exact-i64", nbytes=16, temp_c=40, telemetry_ok=False, new_xid=False, elapsed_s=0, total_s=0), "stop"),
        (dict(opt_in=True, backend="exact-i64", nbytes=16, temp_c=40, telemetry_ok=True, new_xid=True, elapsed_s=0, total_s=0), "stop"),
        (dict(opt_in=True, backend="exact-i64", nbytes=16, temp_c=40, telemetry_ok=True, new_xid=False, elapsed_s=5.1, total_s=0), "stop"),
        (dict(opt_in=True, backend="exact-i64", nbytes=16, temp_c=40, telemetry_ok=True, new_xid=False, elapsed_s=1, total_s=60.1), "stop"),
        (dict(opt_in=True, backend="exact-i64", nbytes=16, temp_c=40, telemetry_ok=True, new_xid=False, elapsed_s=1, total_s=1), "run"),
    ]
    for kwargs, want in samples:
        got, _reason = gpu_decision(**kwargs)
        if got != want:
            raise AssertionError((want, got, kwargs))

    left, right, _ = projection_ternary(2, 4)
    again, _, _ = projection_ternary(2, 4)
    if left != again or right != projection_ternary(2, 4)[1]:
        raise AssertionError("projection generator is not deterministic")
    pw, _, _ = projection_pentary_proposal(2, 4)
    if any(((b + 2) & 0xFF) > 4 for b in pw):
        # stored byte must be one of -2..2
        raise AssertionError("pentary proposal out of range")
    for byte in pw:
        value = byte - 256 if byte >= 128 else byte
        if value not in PENTARY_VALUES:
            raise AssertionError(value)

    # Proof bounds from P08. Arithmetic only.
    if 128 * 16_777_215 > I64_MAX or 128 * 16_777_215 > (1 << 31) - 1:
        raise AssertionError("i32 ternary tile")
    if 128 * 16_777_216 <= (1 << 31) - 1:
        raise AssertionError("i32 ternary tile edge")
    if 256 * 8_388_607 > (1 << 31) - 1 or 256 * 8_388_608 <= (1 << 31) - 1:
        raise AssertionError("i32 pentary tile")
    if 128 * 131_072 != (1 << 24) or 256 * 65_536 != (1 << 24):
        raise AssertionError("f32 transport bound")

    for record in cases:
        safe = record["name"].replace("/", "-")
        write_bytes(out_dir / "cases" / f"{safe}.i64le", i64le(record["output"]))

    receipt = {
        "task": 539,
        "comment": 2601,
        "block": "A",
        "result": "pass",
        "baseline": BASELINE,
        "harness_sha256": sha256(Path(__file__).read_bytes()),
        "python": sys.version,
        "platform": platform.platform(),
        "started_at": started,
        "finished_at": now_chicago(),
        "elapsed_s": round(time.perf_counter() - t0, 6),
        "cuda_used": False,
        "phase_note": "phases_ms are harness selftest timings, not hardware benchmarks",
        "chat_reference_match": True,
        "cases": cases,
        "g4_partials": partials,
        "g4_scaled_f64_epilogue": scaled,
        "tail_padding": "canonical zero-weight digits; padded activations are zero; sum unchanged",
        "bounds": {
            "ternary_term_abs_max": 128,
            "pentary_term_abs_max": 256,
            "i32_tile_ternary": 16777215,
            "i32_tile_pentary": 8388607,
            "f32_k_ternary": 131072,
            "f32_k_pentary": 65536,
        },
    }
    write_json(out_dir / "selftest.json", receipt)
    write_bytes(marker, b"pass\n")
    return receipt


def run_projections(out_dir: Path):
    started = now_chicago()
    t0 = time.perf_counter()
    shapes = []
    for rows, cols in ((1024, 1024), (6912, 2560), (2560, 6912), (2560, 2560)):
        weights, activations, zeros = projection_ternary(rows, cols)
        published = PUBLISHED_PROJECTIONS[(rows, cols)]
        item = {
            "rows_M": rows,
            "cols_K": cols,
            "B": 4,
            "seed": PROJECTION_SEED,
            "generator": "projections.rs xorshift64 low-byte; weight = byte % 3 - 1; activation = raw byte as i8",
            "weight_bytes": len(weights),
            "activation_bytes": len(activations),
            "weight_zero_count": zeros,
            "w_sha256": sha256(weights),
            "x_sha256": sha256(activations),
            "published_w_sha256": published["weights"],
            "published_x_sha256": published["activations"],
            "input_match": False,
            "oracle_i64_le_prior_receipt": published["oracle_i64_le_prior_receipt"],
            "oracle_recomputed_this_session": False,
        }
        item["input_match"] = (
            item["w_sha256"] == item["published_w_sha256"]
            and item["x_sha256"] == item["published_x_sha256"]
        )
        shapes.append(item)
        del weights, activations
    pentary = []
    for rows, cols in ((1024, 1024), (6912, 2560), (2560, 6912), (2560, 2560)):
        weights, activations, stats = projection_pentary_proposal(rows, cols)
        pentary.append({
            "name": PENTARY_PROPOSAL_NAME,
            "prior_baseline": False,
            "rows_M": rows,
            "cols_K": cols,
            "B": 4,
            "seed": PENTARY_PROPOSAL_SEED,
            "seed_registered_in_p09": False,
            "generator": "same xorshift64 as projections.rs; reject byte 255; weight = byte % 5 - 2; then raw i8 activations",
            "stats": stats,
            "weight_bytes": len(weights),
            "activation_bytes": len(activations),
            "w_sha256": sha256(weights),
            "x_sha256": sha256(activations),
        })
        del weights, activations
    matched = all(item["input_match"] for item in shapes)
    receipt = {
        "task": 539,
        "comment": 2601,
        "block": "C",
        "result": "pass" if matched else "fail",
        "baseline": BASELINE,
        "published_source": "docs/benchmarks/e04-projections-20261220.json",
        "started_at": started,
        "finished_at": now_chicago(),
        "elapsed_s": round(time.perf_counter() - t0, 6),
        "measurement": "input hash reproduction only; large GEMM and GPU transfers not run",
        "ternary_shapes": shapes,
        "pentary_proposal": pentary,
        "input_match": matched,
    }
    write_json(out_dir / "projections.json", receipt)
    if not matched:
        raise SystemExit("projection input hashes do not match the published E04 receipt")
    write_e29_plan(out_dir / "e29-plan.md", receipt)
    return receipt


def write_e29_plan(path: Path, projections: dict) -> None:
    lines = [
        "# E29 fixture plan (design only)",
        "",
        "Vikunja #539 comment #2601 block C. No E29 measurement was run.",
        "No device allocation, no large GEMM, no timing claim, no selector change.",
        f"Baseline read-only: `{BASELINE}`.",
        "Source of the ternary generator: `prototype/bitnet/examples/projections.rs`.",
        "The Rust example was not executed in this session.",
        "",
        "## Ternary fixtures",
        "",
        "For each shape, the seed resets to `20261220`. The generator is the",
        "projections.rs xorshift64 (`state ^= state << 13`, `>>= 7`, `<<= 17`),",
        "and each step publishes the low byte. Weights are generated first:",
        "`int8(byte % 3) - 1`, which is the existing slightly biased ternary map",
        "(256 is not divisible by 3). Activations follow: `B = 4` rows of `K`",
        "raw bytes, each interpreted as i8. Layout is row-major `W[M, K]` and",
        "`X[B, K]`.",
        "",
        "Input SHA-256 below was recomputed by `qualify.py` and matched to",
        "`docs/benchmarks/e04-projections-20261220.json`. The `oracle_i64_le`",
        "values are copied from that prior VM receipt. This session did not",
        "recompute those outputs.",
        "",
        "| M | K | B | weight bytes | activation bytes | weight SHA-256 | activation SHA-256 | prior oracle i64le |",
        "|---:|---:|---:|---:|---:|---|---|---|",
    ]
    for item in projections["ternary_shapes"]:
        lines.append(
            f"| {item['rows_M']} | {item['cols_K']} | 4 | {item['weight_bytes']} | "
            f"{item['activation_bytes']} | `{item['w_sha256']}` | `{item['x_sha256']}` | "
            f"`{item['oracle_i64_le_prior_receipt']}` |"
        )
    lines.extend([
        "",
        "The two 17,694,720-byte weight matrices share one hash because `6912*2560`",
        "equals `2560*6912` and both start from the same seed. Activations differ",
        "because `K` differs. Weight zero counts are fixture facts, not a density claim.",
        "",
        "## Pentary proposal",
        "",
        f"`{PENTARY_PROPOSAL_NAME}` is a new fixture. It is not a prior pentary",
        "baseline, projections.rs does not generate it, and seed `20261223` is not",
        "one of the P09 seeds `20261220`, `20261221`, or `20261222`.",
        "Same xorshift and shape list. Weights reject raw byte 255 and map",
        "`byte % 5 - 2`, so the five pentary values are uniform. Activations are",
        "the following raw i8 bytes. Hashes identify the proposal for a later",
        "review; they do not qualify it.",
        "",
        "| M | K | weight SHA-256 | activation SHA-256 |",
        "|---:|---:|---|---|",
    ])
    for item in projections["pentary_proposal"]:
        lines.append(
            f"| {item['rows_M']} | {item['cols_K']} | `{item['w_sha256']}` | `{item['x_sha256']}` |"
        )
    lines.extend([
        "",
        "## Comparison to run later, on the HP, after an exact backend exists",
        "",
        "One logical input per shape, the hashes above, checked against the E01",
        "i64 oracle before any timing. A backend that cannot show every `Y[b, m]`",
        "is `unsupported` for that case. CPU output is not relabelled as GPU output.",
        "",
        "Phases stay separate, in milliseconds, for cold and for warm:",
        "",
        "- cold: new process, driver/context, allocate, pack, H2D weights, H2D activations, compute, synchronize, D2H, total",
        "- warm: prepared weights left resident; per call H2D activations, compute, synchronize, D2H, total",
        "- reuse: pack and H2D-weights raw, and the same cost divided by 1, 16, and 256",
        "",
        "Do not average cold into warm. Do not select Auto from these samples.",
        "Record device, compute capability, driver, free and used VRAM, temperature,",
        "power, and new Xid/PCIe/ACPI lines. Stop at 75C, any new Xid/PCIe/ACPI error,",
        "a failed allocation, or missing telemetry. Keep each compute under 5s and the",
        "session under 60s until a later GO raises the cap. The E28 proof cap of 64 MiB",
        "covers these logical tensors (largest weight matrix 17,694,720 bytes) but is",
        "not authorization to run them.",
        "",
        "HP CPU numbers, when collected, are a same-host comparison only. They need",
        "the same inputs and the same phase split. This plan does not collect them.",
        "",
        "## R730xd, later and separate",
        "",
        "No R730xd command was run. P11 still lists that host as unverified.",
        "A later CPU receipt there uses the same fixture hashes and does not inherit",
        "HP GPU times. Owner-reported 192 GB is not a measurement. VRAM and host RAM",
        "stay different pools; this plan does not treat them as shared memory.",
        "",
        "## Not in this plan",
        "",
        "No E30 selector, no production load, no model-quality claim, no cluster or",
        "RDMA work, and no repository edit. ChatGPT owns the documentation patch.",
        "",
    ])
    write_bytes(path, ("\n".join(lines)).encode())


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError as exc:
        return f"unavailable: {exc}"


def run_preflight(out_dir: Path):
    started = now_chicago()
    before = nvidia_query()
    temp_before = parse_temp(before["csv"]["stdout"])
    journal_before = journal_excerpt()
    pci = {}
    bus = None
    csv_line = (before["csv"]["stdout"] or "").strip().splitlines()
    if csv_line:
        parts = [p.strip() for p in csv_line[0].split(",")]
        if len(parts) > 1:
            bus = parts[1].replace("00000000:", "0000:")
    if bus:
        sysfs = Path("/sys/bus/pci/devices") / bus
        pci = {
            "bus": bus,
            "vendor": read_text(sysfs / "vendor"),
            "device": read_text(sysfs / "device"),
        }
    libraries = probe_compute_libraries()
    driver = {"skipped": True, "reason": "temperature unknown or at cap"}
    if temp_before is not None and temp_before < MAX_TEMP_C:
        driver = cuda_driver_probe()
    after = nvidia_query()
    temp_after = parse_temp(after["csv"]["stdout"])
    journal_after = journal_excerpt()
    before_text = journal_before.get("stdout") or ""
    after_text = journal_after.get("stdout") or ""
    new_lines = [line for line in after_text.splitlines() if line not in before_text.splitlines()]
    identity = {
        "hostname": platform.node(),
        "ssh_connection": os.environ.get("SSH_CONNECTION"),
        "uid": os.getuid(),
        "kernel": platform.release(),
        "os": read_text(Path("/etc/os-release")).split("PRETTY_NAME=")[-1].split("\n")[0].strip('"')
        if "PRETTY_NAME=" in read_text(Path("/etc/os-release")) else read_text(Path("/etc/os-release")),
        "boot_id": read_text(Path("/proc/sys/kernel/random/boot_id")),
        "cpu_model": next(
            (line.split(":", 1)[1].strip() for line in read_text(Path("/proc/cpuinfo")).splitlines()
             if line.lower().startswith("model name")),
            "unavailable",
        ),
        "mem_available_kib": next(
            (line.split()[1] for line in read_text(Path("/proc/meminfo")).splitlines()
             if line.startswith("MemAvailable")),
            "unavailable",
        ),
    }
    admitted = bool(libraries["find_library"] or libraries["files"])
    receipt = {
        "task": 539,
        "comment": 2601,
        "block": "A",
        "result": "recorded",
        "started_at": started,
        "finished_at": now_chicago(),
        "context": "owner HP Spectre host; SSH_CONNECTION unset; /dev/nvidia visible; not the Bootstrap sandbox",
        "identity": identity,
        "pci": pci,
        "nvidia_before": before,
        "nvidia_after": after,
        "temperature_c_before": temp_before,
        "temperature_c_after": temp_after,
        "libraries": libraries,
        "admitted_backend": False,
        "cublas_or_cudart_or_nvrtc_present": admitted,
        "driver_probe": driver,
        "driver_probe_limits": "cuInit, attributes, one context, cuMemGetInfo, cuCtxDestroy; no cuMemAlloc; no kernel",
        "journal_before_xid_or_nvrm": before_text,
        "journal_new_lines_after_probe": new_lines,
        "sudo": False,
        "installs": False,
        "configuration_changes": False,
    }
    write_json(out_dir / "preflight.json", receipt)
    return receipt


def run_gpu(out_dir: Path, opt_in: bool):
    started = now_chicago()
    query = nvidia_query()
    temp = parse_temp(query["csv"]["stdout"])
    telemetry = query["csv"]["returncode"] == 0 and temp is not None
    libraries = probe_compute_libraries()
    if libraries["find_library"] or libraries["files"]:
        backend = "cublas-f32-or-other-not-exact-i64"
    else:
        backend = None
    status, reason = gpu_decision(
        opt_in=opt_in,
        backend=backend,
        nbytes=8 * 4 + 8 * 4 + 2 * 8,
        temp_c=temp,
        telemetry_ok=telemetry,
        new_xid=False,
        elapsed_s=0,
        total_s=0,
    )
    after = nvidia_query()
    receipt = {
        "task": 539,
        "comment": 2601,
        "block": "B",
        "result": status,
        "reason": reason,
        "opt_in": opt_in,
        "backend": backend,
        "kernel_launched": False,
        "device_bytes_allocated": 0,
        "cpu_result_reported_as_gpu": False,
        "temperature_c": temp,
        "temperature_c_after": parse_temp(after["csv"]["stdout"]),
        "started_at": started,
        "finished_at": now_chicago(),
        "caps": {
            "max_device_bytes": MAX_DEVICE_BYTES,
            "max_case_seconds": MAX_CASE_SECONDS,
            "max_total_seconds": MAX_TOTAL_SECONDS,
            "max_temp_c": MAX_TEMP_C,
        },
    }
    write_json(out_dir / "gpu-gate.json", receipt)
    code = {"blocked": 3, "unsupported": 4, "stop": 5, "run": 0}[status]
    return receipt, code


def main(argv):
    parser = argparse.ArgumentParser(description="E28 scratch qualification harness")
    parser.add_argument("command", choices=("selftest", "projections", "preflight", "gpu"))
    parser.add_argument("--out", type=Path, default=SCRATCH_ROOT / "out")
    parser.add_argument("--opt-in", action="store_true")
    args = parser.parse_args(argv)
    out = guard(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if args.command == "selftest":
        receipt = run_selftest(out)
        print(json.dumps({"result": receipt["result"], "cases": len(receipt["cases"])}))
        return 0
    if args.command == "projections":
        receipt = run_projections(out)
        print(json.dumps({"result": receipt["result"], "input_match": receipt["input_match"]}))
        return 0
    if args.command == "preflight":
        receipt = run_preflight(out)
        print(json.dumps({
            "result": receipt["result"],
            "temp_before": receipt["temperature_c_before"],
            "temp_after": receipt["temperature_c_after"],
            "backend_files": receipt["cublas_or_cudart_or_nvrtc_present"],
            "context": receipt["driver_probe"].get("context_created"),
        }))
        return 0
    receipt, code = run_gpu(out, args.opt_in)
    print(json.dumps({"result": receipt["result"], "reason": receipt["reason"], "exit": code}))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
