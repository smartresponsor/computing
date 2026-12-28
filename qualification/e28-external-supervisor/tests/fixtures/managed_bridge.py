"""Synthetic relay witness tests; no native systemd calls."""
import sys
mode=sys.argv[1]
job=sys.stdin.buffer.readline(513)
assert job.startswith(b"JOB ") and job.endswith(b"\n")
print("READY",flush=True)
assert sys.stdin.buffer.readline(16)==b"GO\n"
result=b"RESULT "+job[4:-1]+b" PASS 0 0\n"
witness=b"CONTAINED 0123456789abcdef0123456789abcdef 42 123 removed ZERO\n"
if mode=="missing":
    witness=b""
elif mode=="wrong":
    witness=witness.replace(b"removed",b"populated")
elif mode=="extra":
    witness+=b"EXTRA\n"
elif mode=="zero_inv":
    witness=witness.replace(b"0123456789abcdef0123456789abcdef",b"0"*32)
sys.stdout.buffer.write(result+witness)
sys.stdout.buffer.flush()
sys.exit(7 if mode=="relay_nonzero" else 0)

