"""Offline synthetic supervisor only. Never installed or used in native mode."""
import hashlib,os,pathlib,runpy,socket
root=pathlib.Path(os.environ["E29_OFFLINE_DRAFT"])
W=runpy.run_path(str(root/"worker-contract.py"));A=W["A"]
e=W["registry"]()[os.environ["E28_STAGE2_FIXTURE"]];n=os.environ["E28_STAGE2_NONCE"]
out=pathlib.Path(os.environ["E28_NUMERIC_RECEIPT"]).parent
q=dict(op="worker-bind",campaign=os.environ["E28_STAGE2_CAMPAIGN"],fixture=e["id"],repeat=int(os.environ["E28_STAGE2_REPEAT"]),nonce=n)
m=dict(version=2,scope="e29-pair-pilot",campaign=q["campaign"],worker_sha256=W["WORKER_SHA"],supervisor_sha256=os.environ["E29_OFFLINE_SUPERVISOR_SHA"],cases=[dict(fixture=e["id"],repeat=q["repeat"],output_sha256=e["y_sha256"])])
job,_,_=W["bind"](q,m,W["registry"]())
with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
    s.settimeout(2);s.connect(os.environ["E28_PERSISTENT_SENSOR_SOCKET"])
    for _ in range(4):
        s.sendall(b"S");b=bytearray()
        while not b.endswith(b"\n"):
            part=s.recv(1);assert part;b.extend(part)
        assert b"00000000:01:00.0, 7.5" in b
b,rows,k=e["shape"];g=5 if e["alphabet"]=="ternary" else 3
weights=rows*((k+g-1)//g);x=b*k;guard=b*rows*8+64
raw=(pathlib.Path(os.environ["E29_OFFLINE_DATA"])/(e["id"].rsplit("-b",1)[0]+".y.i64le")).read_bytes()[:b*rows*8]
fields=job.decode().strip().split()
parts=[("PAIR1 "+" ".join(fields[1:10])+" 100 100 100 100 3000 0 1\n").encode()]
for i,mode in enumerate(("cold","warm")):
    parts.append((" ".join(map(str,["STEP1",mode,i+1,1000,e["y_sha256"],i+1,i+1,1,3-i,2,x+guard+(weights if i==0 else 0),guard,weights,100,100,100,100,100]))+"\n").encode())
    parts.append(f"DATA1 {mode} {b*rows} {raw.hex()}\n".encode())
wire=b"".join(parts);pair,outputs=W["exact_wire"](wire,job,e,True)
fault=os.environ["E29_OFFLINE_FAULT"]
for mode,actual in zip(("cold","warm"),outputs,strict=True):
    if mode=="warm" and fault=="bad-output":actual=b"\x00"*len(actual)
    A["exclusive"](out/f"actual-{mode}.i64le",actual)
timing=A["encode"](pair)
if fault=="bad-timing":timing=timing.replace(b'"weight_uploads":1',b'"weight_uploads":2',1)
A["exclusive"](out/"pair-wire.raw",wire);A["exclusive"](out/"pair-timing.json",timing)
A["exclusive"](out/"numeric-receipt.json",A["encode"](dict(status="GPU_E29_PAIR_VERIFIED",job=job.decode().rstrip(),nonce=n,exit=0,guards=2,cleanup="removed",output_sha256=[e["y_sha256"]]*2,wire_sha256=hashlib.sha256(wire).hexdigest(),timing_sha256=hashlib.sha256(timing).hexdigest())))
print("E28_SYNTHETIC_SUPERVISOR_PASS")
