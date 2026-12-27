#!/usr/bin/env python3
"""Offline E28 numerical fixture registry; never loads CUDA or issues grants."""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import struct
from dataclasses import dataclass
from pathlib import Path

SEED = 20261220
EDGE = (1, 2, 3, 5, 7, 31, 32, 33, 63, 64, 65, 127, 128, 129, 255, 256, 257)
CAP = 64 * 1024 * 1024
CANARY_BYTES = 64  # proposed prefix + suffix, not yet implemented in CUDA
I64_MAX = (1 << 63) - 1

@dataclass(frozen=True)
class Case:
    id: str
    stage: int
    kind: str
    b: int
    m: int
    k: int
    x: tuple[int, ...]
    w: tuple[int, ...]
    witness: str = "pending"

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def i8(values: tuple[int, ...]) -> bytes:
    return bytes(v & 255 for v in values)

def i64(values: tuple[int, ...]) -> bytes:
    return b"".join(struct.pack("<q", v) for v in values)

def spec(kind: str) -> tuple[int, int, int]:
    return {"ternary": (3, 5, 1), "pentary": (5, 3, 2)}[kind]

def pack(c: Case) -> bytes:
    base, group, offset = spec(c.kind)
    return bytes(sum(((c.w[row*c.k+j+t] if j+t < c.k else 0)+offset)*base**t
                     for t in range(group))
                 for row in range(c.m) for j in range(0, c.k, group))

def oracle(c: Case) -> tuple[int, ...]:
    base, _, offset = spec(c.kind)
    assert base == 2*offset+1
    if min(c.b,c.m,c.k) < 0 or len(c.x)!=c.b*c.k or len(c.w)!=c.m*c.k:
        raise ValueError("shape/length mismatch")
    if any(not -128 <= v <= 127 for v in c.x) or any(not -offset <= v <= offset for v in c.w):
        raise ValueError("value outside alphabet")
    if 128*offset*c.k > I64_MAX:
        raise ValueError("accumulation bound")
    return tuple(sum(c.x[b*c.k+j]*c.w[m*c.k+j] for j in range(c.k))
                 for b in range(c.b) for m in range(c.m))

def case(id, stage, kind, b, m, k, x, w, witness="pending"):
    return Case(id,stage,kind,b,m,k,tuple(x),tuple(w),witness)

def sampled(id, stage, kind, b, m, k, mode="random"):
    """Versioned SHA256 counter stream, independent of language PRNG versions."""
    _,_,offset = spec(kind)
    def sample(label, idx, size):
        raw = hashlib.sha256(f"{SEED}:{id}:{label}:{idx}".encode("ascii")).digest()
        return int.from_bytes(raw[:8],"little") % size
    x = [sample("x",i,256)-128 for i in range(b*k)]
    w = [sample("w",i,2*offset+1)-offset for i in range(m*k)]
    if mode == "positive": x,w=[127]*(b*k),[offset]*(m*k)
    elif mode == "negative": x,w=[-128]*(b*k),[-offset]*(m*k)
    elif mode == "alternating":
        x=[-128 if i%2==0 else 127 for i in range(b*k)]
        w=[-offset if i%2==0 else offset for i in range(m*k)]
    elif mode == "zero-x": x=[0]*(b*k)
    elif mode == "zero-w": w=[0]*(m*k)
    elif mode == "sparse90": w=[0 if i%10 else (-offset if (i//10)%2 else offset) for i in range(m*k)]
    elif mode != "random": raise ValueError(mode)
    return case(id,stage,kind,b,m,k,x,w)

def fixtures():
    cases = [
        case("e28-ternary-first",1,"ternary",1,2,4,[10,-20,30,127],[1,-1,0,1,-1,-1,1,0],"stage1-pass"),
        case("e28-pentary-extreme",1,"pentary",1,1,4,[-128,127,-1,1],[-2,2,2,-2],"stage1-pass"),
        case("g3-batched-ternary",1,"ternary",2,2,3,[-128,127,0,5,-6,7],[1,-1,1,0,1,-1]),
        case("g4-pentary-partial-0",1,"pentary",1,1,3,[10,-20,30],[2,-1,0]),
        case("g4-pentary-partial-1",1,"pentary",1,1,3,[-128,127,1],[1,2,-2]),
        case("g5-ternary-positive",1,"ternary",1,1,640,[127]*640,[1]*640),
        case("g5-ternary-negative",1,"ternary",1,1,640,[-128]*640,[-1]*640),
        case("g5-pentary-negative",1,"pentary",1,1,320,[-128]*320,[-2]*320),
        case("g6-ternary-tail",1,"ternary",3,5,7,
             [-127,-98,-69,-40,-11,18,47,-110,-81,-52,-23,6,35,64,-93,-64,-35,-6,23,52,81],
             [1,0,-1,1,-1,0,1,0,1,1,-1,0,-1,1,-1,1,0,0,1,-1,-1,1,-1,1,0,-1,1,0,0,-1,-1,1,1,0,-1]),
        case("g7-pentary-tail",1,"pentary",1,2,10,[-128,127,-64,63,-1,0,1,32,-32,100],
             [2,-2,1,-1,0,2,-2,1,-1,2,-1,1,2,-2,2,0,-1,1,-2,0]),
        case("g8-zero-b",1,"ternary",0,2,3,[],[1,0,-1,1,1,1],"pending-no-launch"),
        case("g8-zero-m",1,"pentary",1,0,3,[5,6,7],[],"pending-no-launch"),
        case("g8-zero-k",1,"ternary",2,3,0,[],[]),
    ]
    # Exhaustive signed activations at K=1; each full logical case is immutable.
    # Larger wire results require the separately qualified full-output transport.
    for kind in ("ternary","pentary"):
        base,group,offset=spec(kind)
        alphabet=range(-offset,offset+1)
        cases.append(case(f"s1-k1-all-{kind}",1,kind,256,base,1,range(-128,128),alphabet))
        # All representable byte codes and small tuples; one-hot-like base powers
        # expose digit order as well as unit-weight sum. All 243/125 codes covered.
        weights=list(itertools.product(alphabet,repeat=group))
        cases.append(case(f"s1-exhaustive-codes-{kind}",1,kind,2,len(weights),group,
                          [base**j for j in range(group)]+[1]*group,
                          itertools.chain.from_iterable(weights)))
        for k in (1,2,3):
            weights=list(itertools.product(alphabet,repeat=k))
            cases.append(case(f"s1-tuples-{kind}-k{k}",1,kind,2,len(weights),k,
                              [-128]*(k)+[127 if j%2==0 else -128 for j in range(k)],
                              itertools.chain.from_iterable(weights)))
        for axis in ("b","m","k"):
            for n in EDGE:
                dims={"b":2,"m":3,"k":7}; dims[axis]=n
                cases.append(sampled(f"s2-{kind}-{axis}{n}",2,kind,dims["b"],dims["m"],dims["k"]))
        for k in (640,4096):
            for mode in ("positive","negative","alternating"):
                cases.append(sampled(f"s2-{kind}-k{k}-{mode}",2,kind,1,1,k,mode))
        for mode in ("zero-x","zero-w","sparse90","random"):
            cases.append(sampled(f"s2-{kind}-{mode}",2,kind,3,5,33,mode))
    return cases

GOLDEN={
    "e28-ternary-first":(157,40), "e28-pentary-extreme":(506,),
    "g3-batched-ternary":(-255,127,18,-13), "g4-pentary-partial-0":(40,),
    "g4-pentary-partial-1":(124,), "g5-ternary-positive":(81280,),
    "g5-ternary-negative":(81920,), "g5-pentary-negative":(81920,),
    "g6-ternary-tail":(-40,-98,-47,-69,69,-23,-81,-64,-52,52,-6,-64,-81,-35,35),
    "g7-pentary-tail":(-375,94), "g8-zero-b":(), "g8-zero-m":(), "g8-zero-k":(0,)*6,
}

def entry(c):
    y=oracle(c)
    payload=pack(c)
    bytes_total=len(c.x)+len(payload)+len(y)*8+CANARY_BYTES
    if bytes_total>CAP: raise ValueError("device cap")
    if c.id in GOLDEN and y!=GOLDEN[c.id]: raise ValueError(f"golden mismatch: {c.id}")
    return {"id":c.id,"stage":c.stage,"alphabet":c.kind,"shape":[c.b,c.m,c.k],
            "x_sha256":sha(i8(c.x)),"w_sha256":sha(i8(c.w)),"packed_sha256":sha(payload),
            "y_sha256":sha(i64(y)),"output_elements":len(y),
            "expected_values":list(y) if len(y)<=16 else None,
            "expected_device_bytes_with_canaries":bytes_total,
            "transport":"inline-values" if 0<len(y)<=16 else "full-output-receipt-required" if y else "no-launch",
            "min_repeats":3 if c.stage>=2 else 1,"status":c.witness}

NEGATIVE = [
    {"id":"invalid-ternary-weight","expected":"InvalidWeight","real_gpu_launches_in_offline_fixture":0},
    {"id":"invalid-pentary-weight","expected":"InvalidWeight","real_gpu_launches_in_offline_fixture":0},
    {"id":"ternary-code-243-255","expected":"InvalidCode","real_gpu_launches_in_offline_fixture":0},
    {"id":"pentary-code-125-255","expected":"InvalidCode","real_gpu_launches_in_offline_fixture":0},
    {"id":"noncanonical-tail-both-formats","expected":"NonCanonicalTail","real_gpu_launches_in_offline_fixture":0},
    {"id":"weights-length-mismatch","expected":"LengthMismatch","real_gpu_launches_in_offline_fixture":0},
    {"id":"activations-length-mismatch","expected":"LengthMismatch","real_gpu_launches_in_offline_fixture":0},
    {"id":"inconsistent-empty-shape","expected":"LengthMismatch","real_gpu_launches_in_offline_fixture":0},
    {"id":"inner-dimension-mismatch","expected":"InnerDimensionMismatch","real_gpu_launches_in_offline_fixture":0},
    {"id":"accumulation-overflow-proof","expected":"Overflow","real_gpu_launches_in_offline_fixture":0},
    {"id":"unsupported-format","expected":"UnknownFormat","real_gpu_launches_in_offline_fixture":0},
    {"id":"shape-product-or-ptx-index-overflow","expected":"ShapeOverflow","real_gpu_launches_in_offline_fixture":0},
    {"id":"device-budget-limit-and-overflow","expected":"ResourceLimit","real_gpu_launches_in_offline_fixture":0},
    {"id":"unsupported-backend","expected":"UnsupportedBackend","real_gpu_launches_in_offline_fixture":0},
    {"id":"absent-provider-no-fallback","expected":"BackendUnavailable","real_gpu_launches_in_offline_fixture":0},
    {"id":"provider-fault-no-cpu-fallback","expected":"BackendFault","real_gpu_launches_in_offline_fixture":0},
    {"id":"short-or-long-provider-output","expected":"LengthMismatch","real_gpu_launches_in_offline_fixture":0},
]

def manifest():
    cs=fixtures()
    if len({c.id for c in cs})!=len(cs): raise ValueError("duplicate case id")
    return {"schema":1,"seed":SEED,"generator":"sha256-counter-v1",
            "logical_encoding":"signed i8 two's complement, row major; Y signed little-endian i64",
            "live_authorized":False,"production_ready":False,"device_cap_bytes":CAP,
            "cases":[entry(c) for c in cs],"offline_negative_requirements":NEGATIVE,
            "additional_required_checks":["output canaries on-device both ends on every tail",
                "batch independence","sign symmetry (only representable int8 negation)",
                "split-K additivity","padding neutrality","exact cleanup after every run"],
            "stage3_pending":{"shapes_m_k":[[1024,1024],[2560,2560],[6912,2560],[2560,6912]],"batches":[1,4],
                "min_repeats":3,"status":"not generated or run; separate sizing and current-owner window"},
            "status":"OFFLINE_FIXTURES_ONLY_NOT_GPU_QUALIFICATION"}

def canonical():
    return json.dumps(manifest(),sort_keys=True,indent=2,ensure_ascii=True)+"\n"

def oracle_input() -> bytes:
    """Portable, bounded binary fixture for independent Rust oracle tests."""
    cs=fixtures()
    out=bytearray(b"E28MAT01"+struct.pack("<I",len(cs)))
    for c in cs:
        name=c.id.encode("ascii")
        encoded=pack(c)
        out.extend(struct.pack("<I",len(name))+name)
        out.extend(struct.pack("<BIII",spec(c.kind)[0],c.b,c.m,c.k))
        out.extend(i8(c.x)+i8(c.w)+struct.pack("<I",len(encoded))+encoded+i64(oracle(c)))
    return bytes(out)

def verify_output(case_id: str, raw: bytes) -> None:
    """Check every returned i64 element, not merely a provided digest."""
    by_id = {c.id:c for c in fixtures()}
    if case_id not in by_id:
        raise ValueError("UNKNOWN_CASE")
    expected=i64(oracle(by_id[case_id]))
    if len(raw)!=len(expected):
        raise ValueError("RESULT_LENGTH_MISMATCH")
    if raw!=expected:
        first=next(i for i in range(0,len(raw),8) if raw[i:i+8]!=expected[i:i+8])
        raise ValueError(f"RESULT_VALUE_MISMATCH index={first//8}")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    choice=parser.add_mutually_exclusive_group()
    choice.add_argument("--check",type=Path)
    choice.add_argument("--emit-oracle-input",type=Path)
    choice.add_argument("--verify-output",nargs=2,metavar=("CASE_ID","I64_LE_FILE"))
    args=parser.parse_args()
    if args.emit_oracle_input is not None:
        raw=oracle_input()
        with args.emit_oracle_input.open("xb") as out: out.write(raw)
        print("E28_OFFLINE_ORACLE_INPUT",len(raw),sha(raw))
        return
    if args.verify_output is not None:
        case_id,name=args.verify_output
        # Reject a huge file before allocating; limit to the exact fixture's output.
        by_id={c.id:c for c in fixtures()}
        if case_id not in by_id: raise SystemExit("UNKNOWN_CASE")
        expected_size=by_id[case_id].b*by_id[case_id].m*8
        with Path(name).open("rb") as inp:
            raw=inp.read(expected_size+1)
        verify_output(case_id,raw)
        print("E28_OFFLINE_OUTPUT_MATCH_NOT_GPU_EVIDENCE",case_id,sha(raw))
        return
    text=canonical()
    if args.check is not None:
        if args.check.read_text()!=text: raise SystemExit("MATRIX_DRIFT")
        print("E28_MATRIX_OFFLINE_MANIFEST_PASS",len(fixtures()),sha(text.encode()))
    else: print(text,end="")

if __name__=="__main__": main()
