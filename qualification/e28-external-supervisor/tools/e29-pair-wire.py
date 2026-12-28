"""Strict five-frame E29 decoder, offline only; never opens a socket or a device."""
import importlib.util
from pathlib import Path
import re

spec=importlib.util.spec_from_file_location("e29_contract",Path(__file__).with_name("e29-timing-contract.py"))
contract=importlib.util.module_from_spec(spec)
spec.loader.exec_module(contract)
MAX_DATA_BYTES=16*27648+128
PAIR_NUMBERS=("host_prepare_ns","context_init_ns","release_weights_ns","close_ns","pair_wall_ns","final_live_bytes","release_count")
STEP_NUMBERS=("launches","guard_checks","weight_uploads","allocs","frees","h2d_bytes","d2h_bytes","retained_bytes",*contract.PHASES)

def require(condition,why):
    if not condition:raise ValueError(why)

def tokens(frame,cap,number):
    require(type(frame) is bytes and 0<len(frame)<=cap and frame.endswith(b"\n"),"WIRE_BOUND")
    require(b"\n" not in frame[:-1] and b"\r" not in frame and b"\0" not in frame,"WIRE_LINE")
    try:parts=frame[:-1].decode("ascii").split(" ")
    except UnicodeDecodeError as exc:raise ValueError("WIRE_ASCII") from exc
    require(len(parts)==number and all(parts),"WIRE_FIELDS")
    return parts

def uint(word):
    require(re.fullmatch(r"0|[1-9][0-9]{0,19}",word) is not None,"WIRE_UINT")
    n=int(word)
    require(n<=2**64-1,"WIRE_UINT")
    return n

def decode(frames,expected,case):
    """Returns strict validated timing and actual independent output bytes.
    Does not authenticate the transport or verify native host-safety evidence."""
    require(type(frames) in (tuple,list) and len(frames)==5,"WIRE_COUNT")
    head=tokens(frames[0],2048,17)
    require(head[0]=="PAIR1","WIRE_HEADER")
    binding=dict(zip(contract.IDENTITY,head[1:10],strict=True))
    require(binding==expected,"WIRE_BINDING")
    pair=dict(schema=1,**binding,**dict(zip(PAIR_NUMBERS,map(uint,head[10:]),strict=True)),steps=[])
    raw=[]
    for index,mode in enumerate(("cold","warm")):
        step=tokens(frames[1+index*2],1024,18)
        require(step[:2]==["STEP1",mode],"WIRE_STEP")
        pair["steps"].append(dict(mode=mode,iteration=uint(step[2]),api_wall_ns=uint(step[3]),output_sha256=step[4],
                                  **dict(zip(STEP_NUMBERS,map(uint,step[5:]),strict=True))))
        data=tokens(frames[2+index*2],MAX_DATA_BYTES,4)
        require(data[:2]==["DATA1",mode],"WIRE_DATA")
        count=uint(data[2])
        require(1<=count<=27648 and count==case["output_elements"],"WIRE_OUTPUT_COUNT")
        payload=data[3]
        require(len(payload)==16*count and re.fullmatch("[0-9a-f]+",payload) is not None,"WIRE_OUTPUT_HEX")
        raw.append(bytes.fromhex(payload))
    result=contract.validate_pair(pair,expected,case,raw)
    return pair,raw,result
