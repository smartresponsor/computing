#!/usr/bin/python3
import hashlib,json,os,pathlib,runpy,struct,subprocess,tempfile
W=runpy.run_path("worker-contract.py");A=W["A"];r=W["registry"]()
g=runpy.run_path("stage2-matrix.py")
def rejects(f):
 try:f()
 except (ValueError,OverflowError,struct.error,FileExistsError):return
 raise AssertionError("NEGATIVE_ACCEPTED")
for c in g["fixtures"]():
 if c.stage!=2:continue
 q={"op":"worker-bind","campaign":"a"*32,"fixture":c.id,"repeat":1,"nonce":"b"*32}
 m={"campaign":q["campaign"],"cases":[{"fixture":c.id,"repeat":1,"output_sha256":r[c.id]["y_sha256"]}]}
 job,e,full=W["bind"](q,m,r);y=g["oracle"](c);raw=struct.pack("<"+"q"*len(y),*y)
 value=(f"DATA i64le {len(y)} {raw.hex()}\n" if full else "VALUES "+" ".join(map(str,y))+"\n").encode()
 wire=b"RESULT "+job[4:-1]+b" PASS 0 0\n"+value+b"GUARDS 1\n"
 assert W["exact_wire"](wire,job,e,full)==raw
 for broken in (wire.replace(b"GUARDS 1",b"GUARDS 0"),wire+b"extra\n",wire.replace(b" PASS 0 0",b" PASS 1 0"),wire.replace(value,value[:-2]+b"X\n")):
    rejects(lambda:W["exact_wire"](broken,job,e,full))
 rejects(lambda:W["bind"](dict(q,repeat=2),m,r))
 rejects(lambda:W["bind"](dict(q,path="/bin/bash"),m,r))
with tempfile.TemporaryDirectory() as d:
 p=pathlib.Path(d);q={"campaign":"a"*32,"fixture":"s2-ternary-b1","repeat":1,"nonce":"b"*32};W["reserve"](p,q);rejects(lambda:W["reserve"](p,dict(q,nonce="c"*32)))
p=pathlib.Path("stage2-worker-role-candidate")
fd=W["sealed_elf"](p,W["WORKER_SHA"],W["WORKER_BYTES"],False)
try:
 # The ELF itself refuses caller UID1000 before any input or CUDA.
 r=subprocess.run(["/usr/bin/python3","-I","-B","-c","import os,sys;os.execve(int(sys.argv[1]),['e28-worker','--e28-stage2-inline-candidate'],{'PATH':'/usr/bin:/bin','CUDA_VISIBLE_DEVICES':''})",str(fd)],pass_fds=(fd,),stdin=subprocess.DEVNULL,capture_output=True,timeout=4)
 assert r.returncode==1 and r.stdout==b"" and r.stderr==b"STAGE2_NATIVE_ROLE_REQUIRED\n",(r.returncode,r.stdout,r.stderr)
finally:os.close(fd)
print("E28_STAGE2_WORKER_DATA_CONTRACT_122_PASS_ROLE_DENIED_NO_GPU")

