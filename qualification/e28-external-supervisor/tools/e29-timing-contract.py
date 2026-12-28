#!/usr/bin/env python3
"""Pure validator for an E29 single-context cold/warm measurement pair.

No execution or admission. Expected identity is supplied independently by the
future protected coordinator; full output buffers must come from separate custody.
All timings are host monotonic intervals, not CUDA-event kernel timings.
"""
import hashlib
import re

PAIR_LIMIT_NS = 5_000_000_000
DEVICE_LIMIT = 64 * 1024 * 1024
PHASES = ("alloc_ns", "h2d_ns", "launch_sync_ns", "d2h_ns", "free_ns")
IDENTITY = ("case_id", "campaign_nonce", "worker_sha256", "manifest_sha256",
            "supervisor_sha256", "packed_sha256", "x_sha256", "y_sha256", "pci")
STEP_KEYS = (*PHASES, "mode", "iteration", "api_wall_ns", "output_sha256",
             "launches", "guard_checks", "weight_uploads", "allocs", "frees",
             "h2d_bytes", "d2h_bytes", "retained_bytes")
PAIR_KEYS = (*IDENTITY, "schema", "host_prepare_ns", "context_init_ns",
             "release_weights_ns", "close_ns", "pair_wall_ns", "steps",
             "final_live_bytes", "release_count")

def need(condition, code):
    if not condition:
        raise ValueError(code)

def keys(obj, expected):
    need(type(obj) is dict and set(obj) == set(expected), "SCHEMA")

def integer(value, minimum, maximum, code):
    need(type(value) is int and minimum <= value <= maximum, code)
    return value

def hexstr(value, length):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{" + str(length) + r"}",value) is not None

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def validate_pair(pair, expected, case, output_buffers):
    keys(pair, PAIR_KEYS)
    keys(expected, IDENTITY)
    need(type(pair["schema"]) is int and pair["schema"] == 1, "SCHEMA")
    for field in IDENTITY:
        need(pair[field] == expected[field], "IDENTITY")
    for field in ("worker_sha256","manifest_sha256","supervisor_sha256","packed_sha256","x_sha256","y_sha256"):
        need(hexstr(expected[field],64),"DIGEST")
    need(hexstr(expected["campaign_nonce"],32) and expected["campaign_nonce"] != "0"*32, "NONCE")
    need(expected["pci"] == "00000000:01:00.0", "PCI")
    need(expected["case_id"] == case["id"],"CASE")
    for key in ("packed_sha256","x_sha256","y_sha256"):
        need(expected[key] == case[key],"FIXTURE")
    need(case["alphabet"] in ("ternary","pentary"),"ALPHABET")
    need(type(case["shape"]) is list and len(case["shape"]) == 3,"SHAPE")
    batch, rows, cols = [integer(v,1,27648,"SHAPE") for v in case["shape"]]
    need(batch in (1,4) and (rows,cols) in ((1024,1024),(2560,2560),(6912,2560),(2560,6912)), "SHAPE")
    group = 5 if case["alphabet"] == "ternary" else 3
    weights = rows*((cols+group-1)//group)
    x = batch*cols
    y = batch*rows*8
    guarded_y = y+64
    need(x+weights+guarded_y <= DEVICE_LIMIT, "DEVICE_BUDGET")
    need(case["expected_device_bytes_with_canaries"] == x+weights+guarded_y,"MANIFEST_BYTES")
    need(type(output_buffers) in (tuple,list) and len(output_buffers) == 2,"OUTPUT_COUNT")
    need(type(pair["steps"]) is list and len(pair["steps"]) == 2,"STEP_COUNT")
    sums = []
    for index,(step,raw) in enumerate(zip(pair["steps"],output_buffers,strict=True)):
        keys(step,STEP_KEYS)
        need(step["mode"] == ("cold" if index == 0 else "warm"), "MODE")
        need(type(step["iteration"]) is int and step["iteration"] == index+1,"ORDER")
        need(type(raw) is bytes and len(raw) == y and sha(raw) == expected["y_sha256"],"OUTPUT")
        need(step["output_sha256"] == expected["y_sha256"],"OUTPUT_HASH")
        for key,want in dict(launches=index+1,guard_checks=index+1,weight_uploads=1,
                             allocs=3-index,frees=2,h2d_bytes=x+guarded_y+(weights if index == 0 else 0),
                             d2h_bytes=guarded_y,retained_bytes=weights).items():
            need(type(step[key]) is int and step[key] == want,key.upper())
        wall = integer(step["api_wall_ns"],1,PAIR_LIMIT_NS,"API_WALL")
        phase_total = sum(integer(step[k],1,wall,"PHASE") for k in PHASES)
        need(phase_total <= wall,"PHASE_OVERLAP")
        sums.append(wall)
    need(type(pair["final_live_bytes"]) is int and pair["final_live_bytes"] == 0,"LIVE_BYTES")
    need(type(pair["release_count"]) is int and pair["release_count"] == 1,"RELEASE_COUNT")
    total = sum(sums)+sum(integer(pair[k],1,PAIR_LIMIT_NS,"PAIR_PHASE") for k in
                          ("host_prepare_ns","context_init_ns","release_weights_ns","close_ns"))
    wall = integer(pair["pair_wall_ns"],1,PAIR_LIMIT_NS,"PAIR_WALL")
    need(total <= wall,"PAIR_OVERLAP")
    # This is shape/identity/numerical/timing validation, not host-safety proof.
    return {"status":"PAIR_CONTRACT_VALIDATED_NOT_LIVE_QUALIFICATION",
            "cold_api_ns":sums[0],"warm_api_ns":sums[1],"pair_wall_ns":wall,
            "unattributed_ns":wall-total}
