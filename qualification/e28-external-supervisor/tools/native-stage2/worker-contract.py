#!/usr/bin/python3
"""Fixed Stage2 worker-role data plane; native entry deliberately held."""
import hashlib,json,os,pathlib,re,socket,stat,struct,subprocess,sys,time,runpy,fcntl
ROOT=pathlib.Path(__file__).resolve().parent
A=runpy.run_path(str(ROOT/"admission.py"),run_name="worker_admission")
need=A["need"]
LIVE_WORKER_ROLE_ENABLED=False
WORKER_SHA="21716c930218849385ec04a6ee797dbf732cff145a3dd044d3085753e11b7d3d"
WORKER_BYTES=7402080
MATRIX_SHA=A["MATRIX"]
MAX_WIRE=22016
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
    e=reg[q["fixture"]];need(e["stage"]==2 and e["y_sha256"]==rows[0]["output_sha256"],"MATRIX_BINDING")
    full=e["output_elements"]>16
    session="e28-gold-stage2-full-held-v1" if full else "e28-gold-stage2-inline-held-v1"
    job=f"JOB {session} {q['fixture']} 00000000:01:00.0 {e['y_sha256']} 1\n".encode("ascii")
    return job,e,full
def exact_wire(wire,job,e,full):
    need(0<len(wire)<=MAX_WIRE,"WIRE_CAP")
    lines=wire.splitlines(keepends=True)
    need(len(lines)==3 and lines[0]==b"RESULT "+job[4:-1]+b" PASS 0 0\n" and lines[2]==b"GUARDS 1\n","WIRE_BINDING")
    if full:
        fields=lines[1].rstrip(b"\n").split(b" ")
        need(len(fields)==4 and fields[:2]==[b"DATA",b"i64le"],"FULL_FRAME")
        count=e["output_elements"];need(fields[2]==str(count).encode() and len(fields[3])==16*count and re.fullmatch(rb"[0-9a-f]+",fields[3]),"FULL_COUNT")
        raw=bytes.fromhex(fields[3].decode("ascii"))
    else:
        need(lines[1].startswith(b"VALUES ") and lines[1].endswith(b"\n"),"INLINE_FRAME")
        fields=lines[1][7:-1].split(b" ");need(len(fields)==e["output_elements"],"INLINE_COUNT")
        need(all(re.fullmatch(rb"(?:0|-?[1-9][0-9]*)",x) for x in fields),"INLINE_CANONICAL")
        raw=struct.pack("<"+"q"*len(fields),*(int(x) for x in fields))
    need(lines[1].endswith(b"\n") and hashlib.sha256(raw).hexdigest()==e["y_sha256"],"OUTPUT_DIGEST")
    return raw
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

