#!/usr/bin/python3
"""Offline-only E28 capsule protocol. No GPU, arbitrary commands, paths or runtime activation."""
import hashlib, json, os, pathlib, re, runpy, socket, struct, sys, time
ROOT=pathlib.Path(__file__).resolve().parent
MANIFEST_SHA="c206639742e9312dc8063e70b2d12d680a35f98723caa17acb3a86104461ab08"
GENERATOR_SHA="4965b06894ac58c7a58ab0398360ae6f5855b1d493ee4a9526eb20008f29a804"
LIVE_QUALIFICATION_ENABLED=False
PRODUCTION_READY=False
LIMIT=65536
def require(ok, reason):
    if not ok: raise ValueError(reason)
def sha(raw): return hashlib.sha256(raw).hexdigest()
def strict_pairs(items):
    result={}
    for k,v in items:
        require(k not in result,"DUPLICATE_FIELD")
        result[k]=v
    return result
def decode(raw):
    require(0<len(raw)<=512 and raw.endswith(b"\n"),"REQUEST_FRAME")
    value=json.loads(raw,object_pairs_hook=strict_pairs)
    require(isinstance(value,dict) and set(value)=={"version","op","nonce","fixture","expected_sha256"},"REQUEST_SCHEMA")
    require(type(value["version"]) is int and value["version"]==1 and value["op"]=="cpu-rehearse","CPU_ONLY")
    require(isinstance(value["nonce"],str) and re.fullmatch("[a-f0-9]{32}",value["nonce"]) and value["nonce"]!="0"*32,"NONCE")
    require(isinstance(value["fixture"],str) and re.fullmatch("[a-z0-9-]{1,80}",value["fixture"]),"FIXTURE")
    require(isinstance(value["expected_sha256"],str) and re.fullmatch("[a-f0-9]{64}",value["expected_sha256"]),"DIGEST")
    return value
def registry():
    m=ROOT/"e28-matrix-v1.json";g=ROOT/"stage2-matrix.py"
    require(sha(m.read_bytes())==MANIFEST_SHA and sha(g.read_bytes())==GENERATOR_SHA,"REGISTRY_PIN")
    manifest=json.loads(m.read_bytes())
    gen=runpy.run_path(str(g),run_name="capsule_offline_oracle")
    cases={c.id:c for c in gen["fixtures"]()}
    entries={c["id"]:c for c in manifest["cases"]}
    require(len(entries)==len(cases)==145 and set(entries)==set(cases),"REGISTRY_IDENTITY")
    return gen,cases,entries
def bind(q, r):
    gen,cases,entries=r
    require(q["fixture"] in cases,"UNKNOWN_FIXTURE")
    c=cases[q["fixture"]];e=entries[c.id]
    require(gen["entry"](c)==e,"FIXTURE_PIN")
    require(e["transport"]!="no-launch","NO_LAUNCH_CASE")
    require(q["expected_sha256"]==e["y_sha256"],"EXPECTED_DIGEST")
    require(0<e["output_elements"]<=1280,"OUTPUT_COUNT")
    return c,e
def read_line(s,limit,deadline):
    out=bytearray()
    while len(out)<limit:
        remaining=deadline-time.monotonic()
        require(remaining>0,"DEADLINE")
        s.settimeout(remaining)
        chunk=s.recv(1)
        require(chunk,"EARLY_EOF")
        out.extend(chunk)
        if chunk==b"\n":return bytes(out)
    raise ValueError("FRAME_CAP")
def send(s,obj,deadline):
    raw=(json.dumps(obj,separators=(",",":"),sort_keys=True)+"\n").encode()
    require(len(raw)<=LIMIT,"REPLY_CAP")
    remaining=deadline-time.monotonic();require(remaining>0,"DEADLINE")
    s.settimeout(remaining);s.sendall(raw)
def serve(s,r,timeout=3):
    deadline=time.monotonic()+timeout
    q=decode(read_line(s,512,deadline));c,e=bind(q,r)
    nonce=q["nonce"]
    send(s,{"status":"READY_CPU_ONLY","nonce":nonce,"fixture":c.id,"manifest_sha256":MANIFEST_SHA,"live_authorized":False},deadline)
    require(read_line(s,80,deadline)==("GO "+nonce+"\n").encode(),"GRANT_REQUIRED")
    # Do not accept pipelined extra commands.
    s.setblocking(False)
    try:
        try: extra=s.recv(1)
        except BlockingIOError:extra=None
        require(extra is None,"TRAILING_INPUT_OR_EOF")
    finally:s.setblocking(True)
    gen=r[0]
    values=gen["oracle"](c)
    raw=struct.pack("<"+"q"*len(values),*values)
    require(len(values)==e["output_elements"] and sha(raw)==e["y_sha256"],"ORACLE_MISMATCH")
    send(s,{"status":"CPU_REHEARSAL_ONLY","nonce":nonce,"fixture":c.id,"count":len(values),"output_i64le":raw.hex(),"sha256":sha(raw),"gpu_invoked":False,"live_authorized":False,"production_ready":False},deadline)
def serve_stdio():
    # A future CPU-specific unit may pass its accepted socket here. This file is
    # a draft, never installed by these tests. No file or command from the peer.
    require(os.getuid()==os.geteuid()==1000,"IDENTITY")
    require(not any(pathlib.Path(p).exists() for p in ("/dev/nvidia0","/dev/nvidiactl","/dev/nvidia-uvm","/dev/kvm","/run/user/1000/bus")),"CPU_CAPSULE_SCOPE")
    with socket.socket(fileno=os.dup(0)) as s:serve(s,registry())
if __name__=="__main__":
    require(sys.argv[1:]==["--serve-cpu"],"FIXED_MODE")
    serve_stdio()

