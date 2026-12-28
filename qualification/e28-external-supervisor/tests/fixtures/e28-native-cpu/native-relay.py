#!/usr/bin/python3
"""Adapter for existing Rust IPC supervisor; CPU rehearsal only, no GPU evidence."""
import hashlib,json,os,pathlib,re,select,socket,stat,sys,time,uuid
import runpy
ROOT=pathlib.Path(__file__).resolve().parent
N=runpy.run_path(str(ROOT/"native-client.py"),run_name="native_cpu_client")
M=N["M"];C=N["C"];need=C["require"]
def read_outer(deadline,cap):
    raw=bytearray()
    while len(raw)<cap:
        remaining=deadline-time.monotonic();need(remaining>0,"OUTER_DEADLINE")
        readable,_,_=select.select([0],[],[],remaining);need(readable,"OUTER_DEADLINE")
        b=os.read(0,1);need(b,"OUTER_EOF");raw.extend(b)
        if b==b"\n":return bytes(raw)
    raise ValueError("OUTER_FRAME_CAP")
def request(job,full):
    need(re.fullmatch(rb"JOB [a-z0-9-]{1,80} [a-z0-9-]{1,80} 00000000:01:00\.0 [0-9a-f]{64} 1\n",job),"JOB_SCHEMA")
    fields=job.decode("ascii").strip().split(" ")
    session="e28-gold-stage2-full-held-v1" if full else "e28-gold-stage2-inline-held-v1"
    need(fields[1]==session,"REHEARSAL_FIXTURE_SCOPE")
    q={"version":1,"op":"cpu-rehearse","nonce":uuid.uuid4().hex,"fixture":fields[2],"expected_sha256":fields[4]}
    reg=C["registry"]();_,e=C["bind"](q,reg)
    need(e["stage"]==2 and (e["output_elements"]>16)==full,"STAGE2_TRANSPORT_SCOPE")
    return q,e
def emit(raw):
    sys.stdout.buffer.write(raw);sys.stdout.buffer.flush()
def main(full):
    # The existing Rust adapter must be explicitly in CPU rehearsal mode.
    need(os.environ.get("E28_STAGE1_REHEARSAL")=="cpu-only","CPU_REHEARSAL_REQUIRED")
    deadline=time.monotonic()+8
    job=read_outer(deadline,512);q,e=request(job,full)
    p=N["SOCKET"];st=p.lstat();need(stat.S_ISSOCK(st.st_mode) and st.st_uid==0 and st.st_gid==1000 and stat.S_IMODE(st.st_mode)==0o660,"SOCKET_CUSTODY")
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as peer:
        peer.settimeout(2);peer.connect(str(p));C["send"](peer,q,deadline)
        ready=M["frame"](peer,deadline)
        need(ready["status"]=="MANAGED_READY_CPU_ONLY" and ready["nonce"]==q["nonce"] and ready["fixture"]==q["fixture"],"NATIVE_READY")
        w=ready["witness"];cg=N["verify_identity"](w)
        emit(b"READY\n")
        need(read_outer(deadline,16)==b"GO\n","OUTER_GRANT_REQUIRED")
        N["verify_identity"](w);peer.sendall(("GO "+q["nonce"]+"\n").encode())
        terminal=M["frame"](peer,deadline)
        need(terminal["status"]=="MANAGED_CPU_RESULT_PENDING_OUTER_CLEANUP" and terminal["nonce"]==q["nonce"] and terminal["witness"]==w and terminal["child_exit"]==0 and terminal["child_reaped"] is True and terminal["live_authorized"] is False,"NATIVE_TERMINAL")
        result=terminal["result"];M["validate_result"](result,q,e);need(peer.recv(1)==b"","EOF")
    state=N["cleanup"](w,cg);need(time.monotonic()<deadline,"OUTER_CLEANUP_DEADLINE")
    # CPU-only, synthetic guard. Never use this relay as a GPU qualification receipt.
    raw=bytes.fromhex(result["output_i64le"])
    import struct
    values=struct.unpack("<"+"q"*result["count"],raw)
    payload=("DATA i64le "+str(len(values))+" "+raw.hex()+"\n") if full else "VALUES "+" ".join(map(str,values))+"\n"
    witness=f"CONTAINED {w['invocation']} {w['child']['pid']} {w['child']['start_ticks']} {state} ZERO\n"
    emit(b"RESULT "+job[4:-1]+b" PASS 0 0\n"+payload.encode()+b"GUARDS 1\n"+witness.encode())
if __name__=="__main__":
    need(sys.argv[1:] in (["--guarded-relay"],["--full-relay"]),"FIXED_MODE")
    main(sys.argv[1:]==["--full-relay"])

