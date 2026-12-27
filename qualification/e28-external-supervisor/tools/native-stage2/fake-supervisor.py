#!/usr/bin/python3
"""Offline stand-in only. Never installed or used by the native coordinator."""
import os,socket,pathlib,struct,json,hashlib
n=os.environ["E28_STAGE2_NONCE"];out=pathlib.Path(os.environ["E28_NUMERIC_RECEIPT"]).parent
with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
    s.settimeout(2);s.connect(os.environ["E28_PERSISTENT_SENSOR_SOCKET"])
    for _ in range(4):
        s.sendall(b"S");b=bytearray()
        while not b.endswith(b"\n"):
            part=s.recv(1);assert part;b.extend(part)
        assert b"00000000:01:00.0, 7.5" in b
reg=json.load(open(pathlib.Path(__file__).with_name("e28-matrix-v1.json")))
e=next(x for x in reg["cases"] if x["id"]==os.environ["E28_STAGE2_FIXTURE"]);assert e["expected_values"] is not None
raw=struct.pack("<"+"q"*len(e["expected_values"]),*e["expected_values"])
def write(path,raw):
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,"wb") as f:f.write(raw)
if os.environ.get("E28_FAKE_FAULT")=="bad-output":raw=b"\x00"*len(raw)
write(out/"actual-output.i64le",raw)
write(out/"numeric-receipt.json",json.dumps({"status":"GPU_WORKER_VERIFIED","nonce":n,"exit":0,"guards":1,"cleanup":"removed","output_sha256":hashlib.sha256(raw).hexdigest()}).encode())
print("E28_SYNTHETIC_SUPERVISOR_PASS")

