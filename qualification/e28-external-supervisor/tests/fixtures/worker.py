"""Harmless synthetic IPC fixture. No shell, CUDA, driver or host telemetry."""
import sys
import time

mode = sys.argv[1]
job = sys.stdin.buffer.readline(513)
if not job.startswith(b"JOB ") or not job.endswith(b"\n"):
    sys.exit(2)
binding = job[4:-1]
if mode == "oversize":
    sys.stdout.buffer.write(b"x" * 513)
    sys.stdout.buffer.flush()
    sys.exit(0)
if mode == "early":
    sys.stdout.buffer.write(b"RESULT " + binding + b" PASS 0 0\n")
    sys.stdout.buffer.flush()
    sys.exit(0)
print("READY", flush=True)
if sys.stdin.buffer.readline(16) != b"GO\n":
    sys.exit(3)
if mode == "stall":
    time.sleep(30)
    sys.exit(4)
if mode == "mismatch":
    binding = b"other " + binding.split(b" ", 1)[1]
sys.stdout.buffer.write(b"RESULT " + binding + b" PASS 0 0\n")
if mode == "trailing":
    sys.stdout.buffer.write(b"EXTRA\n")
sys.stdout.buffer.flush()
sys.exit(7 if mode == "nonzero" else 0)
