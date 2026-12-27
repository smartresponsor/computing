#!/usr/bin/python3
"""Trusted Rust IPC relay; native worker only, no CPU fallback."""
import hashlib,json,os,pathlib,socket,stat,sys,time,select,runpy
ROOT=pathlib.Path(__file__).resolve().parent
R=runpy.run_path(str(ROOT/"stage2-worker-role.py"));W=R["W"];P=R["P"];A=R["A"];need=W["need"]
def outer(d,cap):
    b=bytearray()
    while len(b)<cap:
        r,_,_=select.select([0],[],[],R["left"](d));need(r,"OUTER_DEADLINE");x=os.read(0,1);need(x,"OUTER_EOF");b.extend(x)
        if x==b"\n":return bytes(b)
    raise ValueError("OUTER_CAP")
def emit(b):sys.stdout.buffer.write(b);sys.stdout.buffer.flush()
def main(full):
    R["role_context"]("coordinator");d=time.monotonic()+7
    q={"op":"worker-bind","campaign":os.environ["E28_STAGE2_CAMPAIGN"],"fixture":os.environ["E28_STAGE2_FIXTURE"],"repeat":int(os.environ["E28_STAGE2_REPEAT"]),"nonce":os.environ["E28_STAGE2_NONCE"]}
    m=R["manifest"]();job,e,expected_full=W["bind"](q,m,W["registry"]())
    need(full==expected_full and outer(d,512)==job,"RUST_BINDING")
    p=P["path"]("worker");st=p.lstat();need(stat.S_ISSOCK(st.st_mode) and st.st_uid==0 and st.st_gid==os.getgid() and stat.S_IMODE(st.st_mode)==0o660,"PRIVATE_SOCKET")
    receipt=pathlib.Path(os.environ["E28_NUMERIC_RECEIPT"]);need(receipt.is_absolute() and receipt.resolve()==receipt and R["COORD_STATE"] in receipt.parents and receipt.parent.is_dir() and not receipt.exists(),"RECEIPT_PATH")
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
        s.settimeout(R["left"](d));s.connect(str(p));R["send"](s,q,d)
        ready=R["recv"](s,d);need(ready["status"]=="WORKER_READY" and ready["nonce"]==q["nonce"],"READY")
        w=ready["witness"];c=ready["child"];cg=P["verify"](w,"worker")
        need(P["proc"](c["pid"])==c and c["uid"]==w["member"]["uid"] and c["cgroup"]==w["member"]["cgroup"],"CHILD_IDENTITY")
        emit(b"READY\n")
        need(outer(d,16)==b"GO\n","OUTER_GRANT")
        P["verify"](w,"worker");need(P["proc"](c["pid"])==c,"PREGRANT_CHILD")
        R["quiet"](s);R["send"](s,{"op":"grant","nonce":q["nonce"]},d)
        result=R["recv"](s,d)
        need(result["status"]=="WORKER_RESULT_PENDING_OUTER_CLEANUP" and result["nonce"]==q["nonce"] and result["witness"]==w and result["child"]==c and result["exit"]==0,"TERMINAL")
        wire=result["wire"].encode("ascii");raw=W["exact_wire"](wire,job,e,full)
        need(hashlib.sha256(raw).hexdigest()==result["output_sha256"],"OUTPUT_HASH")
        s.settimeout(R["left"](d));need(s.recv(1)==b"","TRAILING")
    state=P["clean"](w,cg);p=P["proc"](c["pid"]);need(p is None or p["start_ticks"]!=c["start_ticks"],"CHILD_REAP")
    A["exclusive"](receipt.parent/"actual-output.i64le",raw)
    A["exclusive"](receipt,A["encode"]({"status":"GPU_WORKER_VERIFIED","job":job.decode().rstrip(),"nonce":q["nonce"],"worker":w,"child":c,"cleanup":state,"output_sha256":hashlib.sha256(raw).hexdigest(),"wire_sha256":hashlib.sha256(wire).hexdigest(),"exit":0,"guards":1}))
    emit(wire+f"CONTAINED {w['invocation']} {c['pid']} {c['start_ticks']} {state} ZERO\n".encode())
if __name__=="__main__":
    need(sys.argv[1:] in (["--guarded-relay"],["--full-relay"]),"FIXED_MODE")
    main(sys.argv[1:]==["--full-relay"])

