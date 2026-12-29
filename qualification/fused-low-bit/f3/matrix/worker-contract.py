#!/usr/bin/python3
"""Fixed Stage2 worker-role data plane; native entry deliberately held."""
import hashlib,json,os,pathlib,re,socket,stat,struct,subprocess,sys,time,runpy,fcntl
ROOT=pathlib.Path(__file__).resolve().parent
A=runpy.run_path(str(ROOT/"admission.py"),run_name="worker_admission")
need=A["need"]
LIVE_WORKER_ROLE_ENABLED=False
WORKER_SHA="b2bdf6b15fae53b03b3bdf9c2b49d91a02875f65541812da44e1db022f58d25a"
WORKER_BYTES=4351552
MATRIX_SHA=A["MATRIX"]
MAX_WIRE=2*(16*6144+128)+4096
PAIR=runpy.run_path(str(ROOT/"e29-pair-wire.py"))
def read_json(raw):
    v=json.loads(raw,object_pairs_hook=A["unique"]);need(isinstance(v,dict),"TYPE");return v
def registry():
    p=ROOT/"e28-matrix-v1.json";raw=p.read_bytes();need(hashlib.sha256(raw).hexdigest()==MATRIX_SHA,"MATRIX_PIN")
    return {v["id"]:v for v in json.loads(raw)["cases"]}
def bind(q,m,reg):
    need(set(q)=={"op","campaign","fixture","repeat","nonce"} and q["op"]=="worker-bind","REQUEST_SCHEMA")
    need(q["campaign"]==m["campaign"] and A["hex_pin"](q["nonce"],32),"CAMPAIGN")
    need(isinstance(q["fixture"],str) and type(q["repeat"]) is int,"CASE_TYPE")
    rows=[r for r in m["cases"] if r["fixture"]==q["fixture"] and r["repeat"]==q["repeat"]]
    need(len(rows)==1,"NOT_ADMITTED")
    e=reg[q["fixture"]];need(e["layout"] in ("group22","group19","blocks8","predecoded") and e["y_sha256"]==rows[0]["output_sha256"],"MATRIX_BINDING")
    full=e["output_elements"]>16
    need(full and m["version"]==2 and m["scope"]=="f3-layout-matrix","E29_SCOPE")
    binding={"case_id":e["id"],"campaign_nonce":q["nonce"],"worker_sha256":m["worker_sha256"],"manifest_sha256":MATRIX_SHA,
             "supervisor_sha256":m["supervisor_sha256"],"packed_sha256":e["packed_sha256"],"x_sha256":e["x_sha256"],"y_sha256":e["y_sha256"],"pci":"00000000:01:00.0"}
    job=("JOB29 "+" ".join(binding[k] for k in PAIR["contract"].IDENTITY)+" 2\n").encode("ascii")
    need(len(job)<=512,"JOB29_CAP");return job,e,True
def outer_job(e):
    return f"JOB f3-gold-pair-held-v1 {e['id']} 00000000:01:00.0 {e['y_sha256']} 2\n".encode("ascii")
def exact_wire(wire,job,e,full):
    need(full and 0<len(wire)<=min(MAX_WIRE,32*e["output_elements"]+4096),"E29_WIRE_CAP")
    fields=job.decode("ascii").strip().split(" ")
    need(len(fields)==11 and fields[0]=="JOB29" and fields[-1]=="2","JOB29_SCHEMA")
    expected=dict(zip(PAIR["contract"].IDENTITY,fields[1:10],strict=True))
    pair,outputs,result=PAIR["decode"](wire.splitlines(keepends=True),expected,e)
    need(result["status"]=="PAIR_CONTRACT_VALIDATED_NOT_LIVE_QUALIFICATION","E29_PAIR_CONTRACT")
    return pair,outputs
def supervisor_wire(e,outputs):
    # Both actual vectors are independently decoded and carried to Rust.
    need(len(outputs)==2 and all(len(raw)==8*e["output_elements"] and hashlib.sha256(raw).hexdigest()==e["y_sha256"] for raw in outputs),"E29_OUTPUT")
    return b"RESULT "+outer_job(e)[4:-1]+b" PASS 0 0\n"+b"".join(f"DATA i64le {e['output_elements']} {raw.hex()}\n".encode("ascii") for raw in outputs)+b"GUARDS 2\n"
def protected_read(path,cap):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        need(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1 and 0<st.st_size<=cap,"E29_FILE_CUSTODY")
        data=f.read(cap+1)
        need(len(data)==st.st_size,"E29_FILE_SIZE")
        return data
def sealed_elf(path,sha,size,owner_required=True):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC);mem=None
    try:
        a=os.fstat(fd)
        need(stat.S_ISREG(a.st_mode) and a.st_size==size and a.st_nlink==1,"FILE_CUSTODY")
        if owner_required:need(a.st_uid==0 and not a.st_mode&0o022,"ROOT_OWNED")
        mem=os.memfd_create("e28-stage2-worker",os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING)
        h=hashlib.sha256();total=0
        while chunk:=os.read(fd,65536):
            total+=len(chunk);need(total<=size,"FILE_CAP");h.update(chunk)
            view=memoryview(chunk)
            while view:view=view[os.write(mem,view):]
        b=os.fstat(fd);need((a.st_ino,a.st_dev,a.st_size,a.st_ctime_ns)==(b.st_ino,b.st_dev,b.st_size,b.st_ctime_ns) and total==size and h.hexdigest()==sha,"FILE_HASH")
        os.fchmod(mem,0o500)
        seals=fcntl.F_SEAL_WRITE|fcntl.F_SEAL_GROW|fcntl.F_SEAL_SHRINK|fcntl.F_SEAL_SEAL;fcntl.fcntl(mem,fcntl.F_ADD_SEALS,seals);need(fcntl.fcntl(mem,fcntl.F_GET_SEALS)==seals,"SEAL")
        os.lseek(mem,0,os.SEEK_SET);return mem
    except BaseException:
        if mem is not None:os.close(mem)
        raise
    finally:os.close(fd)
def reserve(state,q):
    # Private worker state; no retries even before GO.
    A["state_dir"](state)
    campaign=state/q["campaign"]
    try:campaign.mkdir(mode=0o700)
    except FileExistsError:pass
    A["state_dir"](campaign)
    A["exclusive"](campaign/f"{q['fixture']}.{q['repeat']}.attempt",A["encode"](q))
def main():
    # No native service is activated by this draft.
    raise SystemExit("LIVE_WORKER_ROLE_DISABLED")
if __name__=="__main__":main()

