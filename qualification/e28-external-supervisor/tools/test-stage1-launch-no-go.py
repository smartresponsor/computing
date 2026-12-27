#!/usr/bin/env python3
"""Exact stage1 launcher regression: delayed STOP, no GO or CUDA context."""
import hashlib
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parent
ELF_SHA="02d7446f53f296b03814e6e5921a3ddf5da429ff638c35860e2cc745a6e1c5e5"
JOB=b"JOB e28-gold-stage1-20261227 e28-ternary-first 00000000:01:00.0 c684e89b05e7006741978aaa987b4d88d0302adb6a1e21726b112eed40139eee 1\n"

def main():
    assert sys.argv[1:]==["--no-go"]
    assert hashlib.sha256((ROOT/"stage1-worker").read_bytes()).hexdigest()==ELF_SHA
    with tempfile.TemporaryDirectory(prefix="e28-blocking-test-") as sd:
        out=Path(sd); address=str(out/"peer.sock"); err=out/"worker.stderr"
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as listener:
            listener.bind(address);listener.listen(1);listener.settimeout(3)
            proc=subprocess.Popen([sys.executable,"-I","-B",str(ROOT/"stage1-managed-relay.py"),"--launch",address,str(err)],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env={"PATH":"/usr/bin:/bin","LC_ALL":"C","CUDA_VISIBLE_DEVICES":""})
            try:
                peer,_=listener.accept()
                with peer:
                    peer.settimeout(3)
                    pid,uid,_=struct.unpack("3i",peer.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                    assert pid==proc.pid and uid==os.getuid()==1000
                    peer.sendall(b"ADMIT\n"+JOB)
                    ready=b""
                    while not ready.endswith(b"\n"):
                        chunk=peer.recv(64);assert chunk and len(ready)+len(chunk)<=64;ready+=chunk
                    assert ready==b"READY\n"
                    time.sleep(.250)
                    assert proc.poll() is None,"WORKER_DID_NOT_WAIT_FOR_GRANT"
                    peer.sendall(b"STOP\n")
                    assert peer.recv(64)==b"", "UNEXPECTED_RESULT_WITHOUT_GO"
                assert proc.wait(timeout=3)==1
                assert err.read_bytes()==b"LAUNCH_NOT_GRANTED\n"
                print("EXACT_LAUNCHER_DELAYED_STOP_PASS_NO_GO_NO_GPU")
            finally:
                if proc.poll() is None:proc.kill();proc.wait(timeout=2)
if __name__=="__main__":main()
