"""Synthetic maximum-shape IPC only. No GPU, no native role."""
import os,sys
from pathlib import Path
mode=sys.argv[1];job=sys.stdin.buffer.readline(513)
assert job.startswith(b"JOB e28-gold-stage3-model-held-v1 s3-pentary-6912x2560-b4 ") and job.endswith(b"\n")
print("READY",flush=True)
assert sys.stdin.buffer.readline(16)==b"GO\n"
path=Path(os.environ["E28_STAGE3_REFERENCE_DIR"])/"s3-pentary-6912x2560.y.i64le"
assert path.stat().st_size==221184
raw=bytearray(path.read_bytes())
if mode=="byte":raw[0]^=1
hexout=raw.hex()
if mode=="truncated":hexout=hexout[:-2]
if mode=="oversize":hexout+="0"*2048
count=27648+(mode=="wrong_count")
result=b"RESULT "+job[4:-1]+b" PASS 0 0\n"+f"DATA i64le {count} {hexout}\n".encode()+b"GUARDS 1\nCONTAINED 11111111111111111111111111111111 123 456 removed ZERO\n"
if mode=="tail":result+=b"EXTRA\n"
try:
    sys.stdout.buffer.write(result);sys.stdout.buffer.flush()
except BrokenPipeError:sys.exit(2)
sys.exit(7 if mode=="nonzero" else 0)
