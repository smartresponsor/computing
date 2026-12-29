#!/usr/bin/env python3
"""Offline profile test: synthetic timing, real exact bytes, no device or role start."""
import copy,hashlib,json,os,runpy,socket,subprocess,sys,tempfile,time
from pathlib import Path
def sha(raw):return hashlib.sha256(raw).hexdigest()
def rejected(f):
    try:f()
    except (ValueError,KeyError,OSError):return
    raise AssertionError("negative accepted")
def main():
    p,source,wires=map(Path,sys.argv[1:])
    W=runpy.run_path(str(p/"worker-contract.py"));A=W["A"];R=runpy.run_path(str(p/"stage2-worker-role.py"))
    reg=W["registry"]();rows=json.loads((p/"cases.json").read_bytes());now=int(time.time())
    grant=dict(version=2,scope="f3-layout-matrix",campaign="1"*32,boot="test-boot",not_before=now-1,not_after=now+599,matrix_sha256=W["MATRIX_SHA"],worker_sha256=W["WORKER_SHA"],supervisor_sha256=R["SUPERVISOR_SHA"],cases=rows)
    parse=lambda g:A["parse"](A["encode"](g),reg,"test-boot",now,W["WORKER_SHA"],R["SUPERVISOR_SHA"])
    assert parse(grant)==grant and len(reg)==16 and len(rows)==44
    rejected(lambda:parse(dict(grant,scope="f3-layout-pilot")))
    rejected(lambda:parse(dict(grant,not_after=now+1800)))
    rejected(lambda:parse(dict(grant,cases=[dict(rows[0],repeat=2)]+rows[1:])))
    for row in rows:
        assert row["fixture"] in reg
    for bad in [dict(grant,scope="m5-real-pair-pilot"),dict(grant,cases=rows[:1]),dict(grant,cases=list(reversed(rows))),dict(grant,worker_sha256="2"*64),dict(grant,matrix_sha256="2"*64),dict(grant,supervisor_sha256="2"*64),dict(grant,not_after=now),dict(grant,boot="other"),dict(grant,cases=rows+[rows[0]])]:rejected(lambda bad=bad:parse(bad))
    positives=0;negatives=0
    for row in rows:
        q=dict(op="worker-bind",campaign=grant["campaign"],fixture=row["fixture"],repeat=row["repeat"],nonce="1"*32)
        job,e,full=W["bind"](q,grant,reg);assert full and e==reg[row["fixture"]]
        for bad in [dict(q,fixture="m5-bitnet-ffn-up0-b1"),dict(q,repeat=0),dict(q,nonce="0"*32)]:rejected(lambda bad=bad:W["bind"](bad,grant,reg))
    for e in reg.values():
        binding={"case_id":e["id"],"campaign_nonce":"1"*32,"worker_sha256":W["WORKER_SHA"],"manifest_sha256":W["MATRIX_SHA"],"supervisor_sha256":R["SUPERVISOR_SHA"],"packed_sha256":e["packed_sha256"],"x_sha256":e["x_sha256"],"y_sha256":e["y_sha256"],"pci":"00000000:01:00.0"}
        job=("JOB29 "+" ".join(binding[k] for k in W["PAIR"]["contract"].IDENTITY)+" 2\n").encode()
        raw=(wires/(e["id"]+".wire")).read_bytes()
        y=(source/e["id"]/"expected.bin").read_bytes();assert sha(y)==e["y_sha256"]
        pair,out=W["exact_wire"](raw,job,e,True);assert out==[y,y];assert W["supervisor_wire"](e,out).startswith(b"RESULT f3-gold-pair-held-v1 ")
        positives+=1
        for bad in [raw[:-1],raw+b"EXTRA\n",raw.replace(b"STEP1 warm",b"STEP1 cold"),raw.replace(y.hex().encode(),("0" if y.hex()[0]!="0" else "1").encode()+y.hex()[1:].encode()),raw.replace(b"STEP1 cold",b"STEP1 cold "),raw.replace(b"DATA1 warm",b"DATA1 cold")]:
            rejected(lambda bad=bad:W["exact_wire"](bad,job,e,True));negatives+=1
    with tempfile.TemporaryDirectory() as d:
        state=Path(d);state.chmod(0o700);ledger=A["Campaign"](state,grant)
        proof={"numeric_exact":True,"guards":True,"worker_zero":True,"worker_cleanup":True,"sensor_cleanup":True,"journal_continuity":True,"idle_return":True,"timing_pair":True}
        rejected(lambda:ledger.begin(rows[1]["fixture"],1,"2"*32,now))
        i=ledger.begin(rows[0]["fixture"],1,"2"*32,now)
        rejected(lambda:ledger.begin(rows[1]["fixture"],1,"3"*32,now))
        rejected(lambda:ledger.verified_pass(i,"2"*32,dict(proof,idle_return=False)))
        ledger.verified_pass(i,"2"*32,proof)
        rejected(lambda:ledger.begin(rows[1]["fixture"],1,"2"*32,now))
        for index,row in enumerate(rows[1:],1):
            nonce=f"{index+3:032x}"
            assert ledger.begin(row["fixture"],row["repeat"],nonce,now)==index
            ledger.verified_pass(index,nonce,proof)
        rejected(lambda:ledger.begin(rows[0]["fixture"],1,"f"*32,now))
        ledger.close()
    # Real socketpair proves the half-close permits input EOF while preserving reply.
    a,b=socket.socketpair()
    with a,b:
        a.sendall(b"GO\n");a.shutdown(socket.SHUT_WR);assert b.recv(16)==b"GO\n" and b.recv(1)==b"";b.sendall(b"READY");assert a.recv(16)==b"READY"
    # Actual sealed ELF construction only; no exec, no role identity or driver.
    fd=W["sealed_elf"](p/"stage2-worker",W["WORKER_SHA"],W["WORKER_BYTES"],False)
    try:rejected(lambda:os.write(fd,b"x"))
    finally:os.close(fd)
    refusal=0
    for name in ("stage2-worker-role.py","stage2-coordinator.py","stage2-sensor-role.py","e29-private-worker-relay.py"):
        r=subprocess.run([sys.executable,"-I","-B",str(p/name),"--serve"],capture_output=True,timeout=3)
        assert r.returncode!=0 and r.stdout==b"";refusal+=1
    print(f"F3_PROFILE_OFFLINE_PASS {positives} Rust wire positives {negatives} wire negatives 12 grant negatives 132 bind negatives 44 ledger positives and 5 ledger negatives {refusal} role refusals; half-close and ELF seals PASS; NOT_AUTHORIZATION")
if __name__=="__main__":main()
