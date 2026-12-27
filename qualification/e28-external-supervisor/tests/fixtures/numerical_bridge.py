"""Synthetic wire fixture only; never a native containment witness."""
import sys,json,struct,runpy
from pathlib import Path
mode=sys.argv[1]
job=sys.stdin.buffer.readline(513)
assert job.startswith(b"JOB ") and job.endswith(b"\n")
binding=job[4:-1]
print("READY",flush=True)
assert sys.stdin.buffer.readline(16)==b"GO\n"
values=b"VALUES 157 40\n" if b" e28-ternary-first " in binding else b"VALUES 506\n"
full=binding.split(b" ")[0] in (b"e28-gold-stage1-full-guarded-v1",b"e28-gold-stage2-full-held-v1")
guarded=full or binding.split(b" ")[0] in (b"e28-gold-stage1-inline-guarded-v1",b"e28-gold-stage2-inline-held-v1")
if guarded:
    fixture=binding.split(b" ")[1].decode("ascii")
    registry=json.loads((Path(__file__).resolve().parents[2]/"fixtures/e28-matrix-v1.json").read_text())
    if full:
        g=runpy.run_path(str(Path(__file__).resolve().parents[2]/"tools/stage2-matrix.py"))
        y=g["oracle"](next(c for c in g["fixtures"]() if c.id==fixture))
    else:y=next(c["expected_values"] for c in registry["cases"] if c["id"]==fixture)
    values=("VALUES "+" ".join(map(str,y))+"\n").encode("ascii")
if full:
    hexdata=struct.pack("<"+"q"*len(y),*y).hex()
    if mode=="byte":hexdata=("1" if hexdata[0]=="0" else "0")+hexdata[1:]
    if mode=="uppercase":hexdata=hexdata.upper()
    if mode=="truncated":hexdata=hexdata[:-2]
    if mode=="oversize":hexdata+="0"*23000
    count=len(y)+(1 if mode=="wrong_count" else 0)
    values=f"DATA i64le {count} {hexdata}\n".encode()
if mode=="wrong":values=b"VALUES 157 41\n"
if mode=="missing":values=b""
if mode=="extra":values+=b"VALUES 1\n"
if mode=="noncanonical":values=b"VALUES 0157 40\n"
guard=b"GUARDS 1\n" if guarded else b""
if mode=="guard_missing":guard=b""
if mode=="guard_zero":guard=b"GUARDS 0\n"
if mode=="guard_double":guard=b"GUARDS 1\nGUARDS 1\n"
if mode=="guard_noncanonical":guard=b"GUARDS 01\n"
sys.stdout.buffer.write(b"RESULT "+binding+b" PASS 0 0\n"+values+guard+b"CONTAINED 11111111111111111111111111111111 123 456 removed ZERO\n")
sys.stdout.buffer.flush()
sys.exit(7 if mode=="nonzero" else 0)
