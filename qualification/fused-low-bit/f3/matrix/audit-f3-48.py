#!/usr/bin/python3
"""Owner-only F3 four-pair pilot switch, no compute or production service restart."""
import hashlib,json,os,pathlib,stat,subprocess,sys,tempfile,time,uuid
ROOT=pathlib.Path("/opt/aeqh-native/e28-gpu-capsule")
SRC=pathlib.Path('/home/alex/smartresponse/computing-f3-matrix.2Jtmgr/profile')
BOOT="f6043cc4-c37a-4120-9510-5726b556900d"
OLD={'admission.py': '3c6869e41036d8676b833c5336f79a9d8cb01b93110fee64ccfe0006a42ff920', 'worker-contract.py': 'eaae6546482d6a9b585ec993ac72271dec761f601c29fee39af252ba17d21123', 'grant.json': '8b27e916d92cd12975b03707996c6454de60290580649287e2a1d5c7ef8dbd2a'}
NEW={'admission.py': '30b3f8232168f32d928494d5fe4049e3ad9de3d2c2e29575a7eaf2392281c324', 'worker-contract.py': 'fb8bfacd540e4216ed87b9c03dfb6fde650e693d782795555115bfe58fc37cc8'}
STABLE={'e28-matrix-v1.json': '4a2becc114c8ba9a4489cddf8cb5378e3c2875e61d7d147ae9c97c6bdf3edce9', 'e29-pair-wire.py': '81b1d027d9c92f42c38ffe105ee7d864893e48320dbbae163686739cf564c1df', 'e29-private-worker-relay.py': '9b7dac6d37e5481c074d0c8509030cf592fb8555459b7ec5447cda2c123cbb47', 'e29-timing-contract.py': '80d9b3f1bd445f75e51f00e6774677a6a6dc61631494ef01e398196ed3537643', 'roles.py': '5d39a0e6b9ca8ce833a25e8f02197e9270605992b6a93035a677e22e17a279f2', 'sensor-contract.py': '15423926fe3af57eb2acd6dd8f11c5be44dfa706d07b714f9f5fb03adf151012', 'stage0-preflight.py': 'd405ddd35c7342c804ff81d6a8c12b15aa17f1a5924f4ff9ee6e467a29b61e3c', 'stage2-coordinator.py': '39e95fa537da4b8311e6d0f20f3480725b1d267c7074da32be4cdb561e9f85fc', 'stage2-sensor-role.py': '9de1f9ddb3bcb56c1cbfbc8812a13fd9202bc6e66214357a2ffb482d9f4b06ce', 'stage2-supervisor': '6b475036d664eafa0a625b08c6f81f8f8072b1627d260e8b3cd68f5e9a69aa17', 'stage2-worker': 'b2bdf6b15fae53b03b3bdf9c2b49d91a02875f65541812da44e1db022f58d25a', 'stage2-worker-role.py': '275052fce1878211dfe1cb8886c6dd9e12b3d04161ace51889958314fb2a4dbd', 'stage2-private-worker-relay.py': '86f31299d4d247d1e1cc54ae74582d3ae30da79cd59e3491959a16a73d92596f'}
CASE_SHA='461f70ad7a2138af68e76cac18d77dd7de72e6cb4240188f11a20062f20ee3ab'
SOCKETS=tuple("aeqh-e28-gpu-"+r+".socket" for r in ("coordinator","sensor","worker"))
def need(ok,why):
    if not ok:raise RuntimeError(why)
def digest(data):return hashlib.sha256(data).hexdigest()
def directory(path,uid):
    st=path.lstat();need(stat.S_ISDIR(st.st_mode) and st.st_uid==uid and not st.st_mode&0o022 and path.resolve()==path,"DIRECTORY_CUSTODY:"+str(path))
    return os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC)
def read(d,name,uid,pin=None,cap=16_000_000):
    fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC,dir_fd=d)
    with os.fdopen(fd,"rb") as f:
        a=os.fstat(f.fileno());need(stat.S_ISREG(a.st_mode) and a.st_uid==uid and a.st_nlink==1 and 0<=a.st_size<=cap and not a.st_mode&0o022,"FILE_CUSTODY:"+name)
        raw=f.read(cap+1);b=os.fstat(f.fileno())
        need(len(raw)==a.st_size and (a.st_dev,a.st_ino,a.st_size,a.st_ctime_ns)==(b.st_dev,b.st_ino,b.st_size,b.st_ctime_ns) and (pin is None or digest(raw)==pin),"FILE_PIN:"+name)
        return raw,(a.st_uid,a.st_gid,stat.S_IMODE(a.st_mode))
def json_state(path):
    d=directory(path.parent,989)
    try:
        raw,meta=read(d,path.name,989,cap=1_000_000);need(meta[2]==0o600,"LEDGER_MODE")
        return json.loads(raw)
    finally:os.close(d)
def command(*args):
    return subprocess.run(args,check=True,capture_output=True,text=True,timeout=20,env={"PATH":"/usr/bin:/bin","LC_ALL":"C"}).stdout.strip()
def pids():
    return tuple(command("/usr/bin/systemctl","show",s,"-p","MainPID","--value") for s in ("native-bootstrap.service","console-mcp.service","repo-mcp.service"))
def idle_sockets(count):
    for s in SOCKETS:
        need(command("/usr/bin/systemctl","is-active",s)=="active" and command("/usr/bin/systemctl","show",s,"-p","NConnections","--value")=="0" and command("/usr/bin/systemctl","show",s,"-p","NAccepted","--value")==str(count),"SOCKET_BUSY_OR_CHANGED")
def no_roles():
    need(not command("/usr/bin/systemctl","list-units","--type=service","--state=active,activating,deactivating","--no-legend","--plain","aeqh-e28-gpu-*.service"),"ACTIVE_ROLE")

def audit_journal(case,fd,log,boot):
    import re
    normalized=boot.replace('-',''); flagged=re.compile(r'\b(xid|nvrm|aer|pcie|acpi)\b|fallen off',re.I)
    snapshots={}
    for label in ('before','after'):
        for kind in ('anchor','recent'):
            name=f'{label}-{kind}.jsonl';raw=read(fd,name,989,cap=262144)[0]
            records=[json.loads(line) for line in raw.splitlines()]
            need((kind!='anchor' or len(records)==1) and all(r.get('_BOOT_ID')==normalized and r.get('_TRANSPORT')=='kernel' and isinstance(r.get('MESSAGE'),str) and r.get('__CURSOR') for r in records),'PREFLIGHT_JOURNAL')
            if kind=='recent':need(not any(flagged.search(r['MESSAGE']) for r in records),'RECENT_FAULT')
            snapshots[name]=dict(sha256=digest(raw),records=len(records))
    calls=re.findall(rb'E28_JOURNAL_QUERY seq=(\d+) kind=(boot|anchor|delta) elapsed_us=\d+ result=Ok\((\d+)\)',log)
    need(len(calls)>2 and len(calls)==log.count(b'E28_JOURNAL_QUERY seq='),'JOURNAL_LOG_COUNT')
    need([int(n) for n,_,_ in calls]==list(range(1,len(calls)+1)),'JOURNAL_SEQ')
    jf=directory(case/'journal',989); anchor=None;seen=set();hashes=[];deltas=0;new_records=0
    def parse(raw):
        text=raw.decode('utf-8');need(text.endswith('\n\n') and '\r' not in text,'JOURNAL_EXPORT')
        out=[]
        for record in text[:-2].split('\n\n'):
            entries=[line.split('=',1) for line in record.splitlines()]
            need(all(len(e)==2 for e in entries) and len({e[0] for e in entries})==len(entries),'JOURNAL_FIELDS')
            v=dict(entries);need(v['_BOOT_ID']==normalized and v['_TRANSPORT']=='kernel' and v['__CURSOR'] and v['__MONOTONIC_TIMESTAMP'].isdigit(),'JOURNAL_IDENTITY')
            out.append((v['_BOOT_ID'],v['__CURSOR'],int(v['__MONOTONIC_TIMESTAMP']),v['MESSAGE']))
        need(0<len(out)<=1000,'JOURNAL_RECORDS');return out
    try:
        names=[]
        for seq,kind,size in calls:
            kind=kind.decode();name=f'{int(seq):04}-{kind}.raw';names.append(name)
            raw=read(jf,name,989,cap=262144)[0];need(len(raw)==int(size),'JOURNAL_SIZE')
            hashes.append(dict(name=name,sha256=digest(raw),bytes=len(raw)))
            if kind=='boot':need(raw.decode().strip().replace('-','')==normalized,'BOOT_MISMATCH')
            elif kind=='anchor':
                records=parse(raw);need(len(records)==1 and anchor is None,'ANCHOR');anchor=records[0];seen.add(anchor[1])
            else:
                records=parse(raw);need(anchor is not None and records[0]==anchor,'CURSOR_CONTINUITY')
                for rec in records[1:]:
                    need(rec[1] not in seen and rec[2]>=anchor[2] and len(seen)<1000 and not flagged.search(rec[3]),'JOURNAL_DELTA')
                    seen.add(rec[1]);anchor=rec;new_records+=1
                deltas+=1
        need(set(os.listdir(jf))==set(names) and anchor is not None and deltas>0,'JOURNAL_FILE_SET')
    finally:os.close(jf)
    return dict(queries=len(calls),delta_queries=deltas,new_records=new_records,snapshots=snapshots,files=hashes)
def audit(prior,PILOT,PINNED_PILOT):
    import datetime,math,re
    state=pathlib.Path('/var/lib/aeqh-e28-coordinator')/prior['campaign']
    need(json_state(state/'manifest.json')=={'fingerprint':digest((json.dumps(prior,sort_keys=True,separators=(',',':'))+'\n').encode())},'PRIOR_MANIFEST')
    q=directory(PILOT,1000); audited=[]
    try:
        for i,row in enumerate(prior['cases']):
            raw,meta=read(q,f'{i}.json',1000,PINNED_PILOT[i],cap=1_000_000);need(meta[2]==0o600,'CLIENT_MODE')
            x=json.loads(raw);n=x['nonce'];need(x['fixture']==row['fixture'] and x['repeat']==row['repeat'] and x['status']=='GPU_F3_PAIR_PASS_NOT_FULL_QUALIFICATION' and x['live_authorized'] is True,'PRIOR_CLIENT')
            need(json_state(state/f'{i}.begin')=={'fixture':row['fixture'],'repeat':row['repeat'],'nonce':n} and json_state(state/f'{i}.terminal')=={'nonce':n,'status':'VERIFIED_PASS'},'PRIOR_LEDGER')
            fd=directory(state/f'case-{i}',989)
            try:
                for name,key in [('numeric-receipt.json','numeric_receipt_sha256'),('pair-wire.raw','pair_wire_sha256'),('pair-timing.json','pair_timing_sha256'),('supervisor.log','supervisor_log_sha256'),('sensor.raw','sensor_sha256')]:
                    read(fd,name,989,x[key],cap=1_000_000)
                log=read(fd,'supervisor.log',989,x['supervisor_log_sha256'],cap=262144)[0]
                need(b'F3_GPU_PAIR_SUPERVISOR_PASS\n' in log,'SUPERVISOR_MARKER')
                numeric=json.loads(read(fd,'numeric-receipt.json',989,x['numeric_receipt_sha256'],cap=4096)[0])
                need(numeric['status']=='GPU_F3_PAIR_VERIFIED' and numeric['nonce']==n and numeric['exit']==0 and numeric['guards']==2 and numeric['cleanup'] in ('empty','removed') and numeric['output_sha256']==[row['output_sha256']]*2 and numeric['wire_sha256']==x['pair_wire_sha256'] and numeric['timing_sha256']==x['pair_timing_sha256'],'NUMERIC_RECEIPT')
                for mode,expected in zip(('cold','warm'),x['output_i64le'],strict=True):
                    actual=read(fd,f'actual-{mode}.i64le',989,row['output_sha256'],cap=1_000_000)[0];need(actual==bytes.fromhex(expected),'RAW_OUTPUT')
                result=json.loads(read(fd,'receipt.json',989,cap=1_000_000)[0])
                coord=x.pop('coordinator_cleanup');need(result==x and coord in ('empty','removed') and x['worker_cleanup'] in ('empty','removed') and x['sensor_cleanup'] in ('empty','removed') and x['pair']['final_live_bytes']==0,'PROTECTED_RECEIPT')
                sensor=read(fd,'sensor.raw',989,x['sensor_sha256'],cap=65536)[0];frames=sensor.split(b'\n')[:-1]
                need(len(frames)==x['samples'] and len(frames)>0,'SENSOR_COUNT')
                temps=[];powers=[];used=[];gaps=[];last=None
                for f in frames:
                    v=[t.strip() for t in f.decode('ascii').split(',')]
                    need(len(v)==12 and v[1:3]==['00000000:01:00.0','7.5'] and all(t=='Not Active' for t in v[7:]),'SENSOR_FIELDS')
                    t,p,u,util=map(float,v[3:7]);need(all(math.isfinite(j) and j>=0 for j in (t,p,u,util)) and t<75 and util<=100,'SENSOR_LIMIT')
                    stamp=datetime.datetime.strptime(v[0],'%Y/%m/%d %H:%M:%S.%f')
                    if last is not None:
                        gap=(stamp-last).total_seconds();need(0<gap<=.200,'SENSOR_GAP');gaps.append(gap)
                    last=stamp;temps.append(t);powers.append(p);used.append(u)
                journal=audit_journal(state/f'case-{i}',fd,log,prior['boot']);audited.append(dict(journal=journal,index=i,samples=len(frames),max_temp_c=max(temps),max_power_w=max(powers),max_vram_mib=max(used),max_gap_ms=max(gaps,default=0)*1000,client_sha256=PINNED_PILOT[i],sensor_sha256=x['sensor_sha256']))
            finally:os.close(fd)
    finally:os.close(q)
    return audited
def main():
    need(os.getuid()==os.geteuid()==0 and sys.argv[1:]==['--audit-f3-48'],'OWNER_REQUIRED')
    no_roles();idle_sockets(44)
    grantpath=directory(ROOT,0)
    try:current=json.loads(read(grantpath,'grant.json',0,'0017922e43943f96b01308a7db039da915145bc520f00c1b43bd0620a7f25d5a')[0])
    finally:os.close(grantpath)
    ref=pathlib.Path('/home/alex/smartresponse/.worktrees/computing-fused-low-bit-20261228/qualification/fused-low-bit/f3/matrix/gpu-matrix-receipt.json')
    fd=directory(ref.parent,1000)
    try:receipt=json.loads(read(fd,ref.name,1000,'ca1f2ecfbfdab87bfb6c5bd2c777248544593ba96e85d74eecefc6eeb9d7a14b',cap=2_000_000)[0])
    finally:os.close(fd)
    need(receipt['gpu_pairs']==48 and receipt['gpu_launches']==96 and receipt['grants'][1]==current,'MATRIX_PIN')
    allrows=[]
    for grant,path in zip(receipt['grants'],receipt['raw_client_dirs'],strict=True):
        rows=[r for r in receipt['rows'] if r['campaign']==grant['campaign']]
        need(len(rows)==len(grant['cases']) and [r['index'] for r in rows]==list(range(len(rows))),'RECEIPT_ROWS')
        part=audit(grant,pathlib.Path(path),tuple(r['client_receipt_sha256'] for r in rows))
        allrows.extend(dict(campaign=grant['campaign'],**r) for r in part)
    need(len(allrows)==48 and sum(r['samples'] for r in allrows)==receipt['sensor_samples'],'AUDIT_TOTAL')
    no_roles();idle_sockets(44)
    report=dict(status='F3_PROTECTED_ROOT_AUDIT_PASS',pairs=48,launches=96,samples=sum(r['samples'] for r in allrows),max_temp_c=max(r['max_temp_c'] for r in allrows),max_power_w=max(r['max_power_w'] for r in allrows),max_vram_mib=max(r['max_vram_mib'] for r in allrows),max_gap_ms=max(r['max_gap_ms'] for r in allrows),journal_queries=sum(r['journal']['queries'] for r in allrows),new_kernel_records=sum(r['journal']['new_records'] for r in allrows),matrix_receipt_sha256='ca1f2ecfbfdab87bfb6c5bd2c777248544593ba96e85d74eecefc6eeb9d7a14b',rows=allrows)
    dest=SRC.parent;d=directory(dest,1000)
    try:
        data=(json.dumps(report,sort_keys=True,separators=(',',':'))+'\n').encode()
        out=os.open('root-audit.json',os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_WRONLY|os.O_CLOEXEC,0o444,dir_fd=d)
        with os.fdopen(out,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno());os.fchmod(f.fileno(),0o444)
        os.fsync(d)
    finally:os.close(d)
    report.pop('rows')
    print(json.dumps(dict(**report,receipt=str(dest/'root-audit.json'),sha256=digest(data))),flush=True)
if __name__=='__main__':main()
