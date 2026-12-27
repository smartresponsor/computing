#!/usr/bin/python3
"""Offline owner campaign admission contract; no GPU executable or service activation."""
import fcntl,hashlib,json,os,pathlib,re,stat,time
MATRIX="c206639742e9312dc8063e70b2d12d680a35f98723caa17acb3a86104461ab08"
MAX_PILOT=4
MAX_WINDOW=1800
LIVE_QUALIFICATION_ENABLED=False
PRODUCTION_READY=False
def need(ok,why):
    if not ok:raise ValueError(why)
def unique(pairs):
    o={}
    for k,v in pairs:need(k not in o,"DUPLICATE_FIELD");o[k]=v
    return o
def hex_pin(v,n=64):return isinstance(v,str) and re.fullmatch("[0-9a-f]{"+str(n)+"}",v) is not None and v!="0"*n
def parse(raw,registry,boot,now,artifact,supervisor):
    need(0<len(raw)<=8192,"MANIFEST_CAP")
    m=json.loads(raw,object_pairs_hook=unique)
    need(isinstance(m,dict) and set(m)=={"version","campaign","boot","not_before","not_after","matrix_sha256","worker_sha256","supervisor_sha256","cases","scope"},"MANIFEST_SCHEMA")
    need(type(m["version"]) is int and m["version"]==1 and m["scope"]=="e28-stage2-pilot","SCOPE")
    need(hex_pin(m["campaign"],32) and m["boot"]==boot,"BOOT_OR_CAMPAIGN")
    need(all(type(m[k]) is int for k in ("not_before","not_after")) and 0<m["not_after"]-m["not_before"]<=MAX_WINDOW and m["not_before"]<=now<m["not_after"],"WINDOW")
    need(m["matrix_sha256"]==MATRIX and hex_pin(artifact) and m["worker_sha256"]==artifact and hex_pin(supervisor) and m["supervisor_sha256"]==supervisor,"ARTIFACT_PIN")
    rows=m["cases"];need(isinstance(rows,list) and 1<=len(rows)<=MAX_PILOT,"PILOT_BUDGET")
    seen=set()
    for row in rows:
        need(isinstance(row,dict) and set(row)=={"fixture","repeat","output_sha256"},"CASE_SCHEMA")
        id=row["fixture"];rep=row["repeat"]
        need(isinstance(id,str) and id in registry and registry[id]["stage"]==2 and registry[id]["transport"]!="no-launch","CASE_ID")
        need(type(rep) is int and 1<=rep<=registry[id]["min_repeats"] and (id,rep) not in seen,"REPEAT")
        need(row["output_sha256"]==registry[id]["y_sha256"],"EXPECTED_OUTPUT")
        seen.add((id,rep))
    return m
def state_dir(path):
    s=path.lstat()
    need(stat.S_ISDIR(s.st_mode) and s.st_uid==os.getuid() and not s.st_mode&0o077 and path.resolve()==path,"STATE_CUSTODY")
def exclusive(path,data):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
    with os.fdopen(fd,"wb") as f:f.write(data);f.flush();os.fsync(f.fileno())
    d=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY);os.fsync(d);os.close(d)
def read_state(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
    with os.fdopen(fd,"rb") as f:
        s=os.fstat(f.fileno());need(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o600 and s.st_nlink==1 and s.st_size<=4096,"STATE_FILE")
        return json.loads(f.read(4097),object_pairs_hook=unique)
def encode(x):return (json.dumps(x,sort_keys=True,separators=(",",":"))+"\n").encode()
class Campaign:
    # The final coordinator must own this private state directory under a
    # dedicated service identity unavailable to the Bootstrap client.
    def __init__(self,state,manifest):
        state_dir(state);self.state=state;self.m=manifest
        self.lock=os.open(state/"campaign.lock",os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
        try:
            st=os.fstat(self.lock);need(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1,"LOCK_CUSTODY")
            fcntl.flock(self.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BaseException:os.close(self.lock);raise
        try:
            fingerprint=hashlib.sha256(encode(manifest)).hexdigest()
            pin=state/"manifest.json"
            if pin.exists():need(read_state(pin)=={"fingerprint":fingerprint},"MANIFEST_DRIFT")
            else:exclusive(pin,encode({"fingerprint":fingerprint}))
        except BaseException:self.close();raise
    def close(self):
        if self.lock is not None:os.close(self.lock);self.lock=None
    def begin(self,fixture,repeat,nonce,now):
        need(self.lock is not None,"CAMPAIGN_CLOSED")
        need(self.m["not_before"]<=now<self.m["not_after"] and hex_pin(nonce,32),"EXPIRED_OR_NONCE")
        rows=self.m["cases"]
        # Enforce order, no replay and no retries after any prior unverified case.
        for i,row in enumerate(rows):
            start=self.state/f"{i}.begin";end=self.state/f"{i}.terminal"
            if start.exists():
                b=read_state(start)
                need(b["nonce"]!=nonce,"REPLAY_NONCE")
                need(end.exists() and read_state(end)=={"nonce":b["nonce"],"status":"VERIFIED_PASS"},"PREVIOUS_UNVERIFIED")
                continue
            need(not end.exists(),"ORPHAN_TERMINAL")
            need(row["fixture"]==fixture and row["repeat"]==repeat,"CASE_ORDER")
            exclusive(start,encode({"nonce":nonce,"fixture":fixture,"repeat":repeat}))
            return i
        raise ValueError("CAMPAIGN_EXHAUSTED")
    def verified_pass(self,index,nonce,proof):
        # Intended solely for coordinator internal call, not the socket API.
        need(self.lock is not None and type(index) is int and 0<=index<len(self.m["cases"]),"INDEX")
        b=read_state(self.state/f"{index}.begin");need(b["nonce"]==nonce,"NONCE")
        need(proof=={"numeric_exact":True,"guards":True,"worker_zero":True,"worker_cleanup":True,"sensor_cleanup":True,"journal_continuity":True,"idle_return":True},"PROOF")
        exclusive(self.state/f"{index}.terminal",encode({"nonce":nonce,"status":"VERIFIED_PASS"}))

