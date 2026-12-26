"""Synthetic wire fixture only; never a native containment witness."""
import sys
mode=sys.argv[1]
job=sys.stdin.buffer.readline(513)
assert job.startswith(b"JOB ") and job.endswith(b"\n")
binding=job[4:-1]
print("READY",flush=True)
assert sys.stdin.buffer.readline(16)==b"GO\n"
values=b"VALUES 157 40\n" if b" e28-ternary-first " in binding else b"VALUES 506\n"
if mode=="wrong":values=b"VALUES 157 41\n"
if mode=="missing":values=b""
if mode=="extra":values+=b"VALUES 1\n"
if mode=="noncanonical":values=b"VALUES 0157 40\n"
sys.stdout.buffer.write(b"RESULT "+binding+b" PASS 0 0\n"+values+b"CONTAINED 11111111111111111111111111111111 123 456 removed ZERO\n")
sys.stdout.buffer.flush()
sys.exit(7 if mode=="nonzero" else 0)
