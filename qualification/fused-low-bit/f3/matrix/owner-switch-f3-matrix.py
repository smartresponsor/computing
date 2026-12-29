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
        a=os.fstat(f.fileno());need(stat.S_ISREG(a.st_mode) and a.st_uid==uid and a.st_nlink==1 and 0<a.st_size<=cap and not a.st_mode&0o022,"FILE_CUSTODY:"+name)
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
def fsync_root():
    d=os.open(ROOT,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW);os.fsync(d);os.close(d)
def replace(name,data,meta):
    fd,path=tempfile.mkstemp(prefix=".owner-e29-",dir=ROOT)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(data);os.fchown(f.fileno(),meta[0],meta[1]);os.fchmod(f.fileno(),meta[2]);f.flush();os.fsync(f.fileno())
        os.replace(path,ROOT/name);fsync_root()
    finally:
        if os.path.exists(path):os.unlink(path)

PILOT=pathlib.Path('/home/alex/smartresponse/computing-f3-held-profile.FVT0Rk/activation-profile/receipts-200a0eb6ef6a4ffa8a09284c2024d537')
PINNED_PILOT=('8d04086e878e2383486c0083771eab1fd159d3ea47a3f8288a0a8baede8370e3','6e1844d72d7489fa6a706b1ad16d617cadb2e9148b022501e141ae5047a84fd6','5783175eb75c659cc5dfd6a24df66d6b3563295c19e50ee9bcf18e5a460e2fd6','c0dcfa3b137a285ce13f6f1647450b6f529738b4e50aee2619af78487542e396')
def audit(prior):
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
                audited.append(dict(index=i,samples=len(frames),max_temp_c=max(temps),max_power_w=max(powers),max_vram_mib=max(used),max_gap_ms=max(gaps,default=0)*1000,client_sha256=PINNED_PILOT[i],sensor_sha256=x['sensor_sha256']))
            finally:os.close(fd)
    finally:os.close(q)
    return audited
def main():
    need(os.getuid()==os.geteuid()==0 and sys.argv[1:]==['--activate-f3-matrix-44'],'OWNER_REQUIRED')
    need(pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip()==BOOT,'BOOT_CHANGED')
    r=directory(ROOT,0)
    try:
        old={k:read(r,k,0,h) for k,h in OLD.items()}
        for k,h in STABLE.items():read(r,k,0,h)
    finally:os.close(r)
    prior=json.loads(old['grant.json'][0]);need(prior['scope']=='f3-layout-pilot' and prior['campaign']=='200a0eb6ef6a4ffa8a09284c2024d537' and len(prior['cases'])==4 and prior['boot']==BOOT,'PRIOR_SCOPE')
    idle_sockets(4);no_roles();before=pids();need(all(p.isdigit() and int(p)>1 for p in before),'RUNTIME_HEALTH')
    verified=audit(prior)
    d=directory(SRC,1000)
    try:
        new={k:read(d,k,1000,h)[0] for k,h in NEW.items()}
        rows=json.loads(read(d,'cases.json',1000,CASE_SHA)[0])
    finally:os.close(d)
    need(len(rows)==44 and len({(r['fixture'],r['repeat']) for r in rows})==44 and not {(r['fixture'],r['repeat']) for r in rows}&{(r['fixture'],r['repeat']) for r in prior['cases']},'MATRIX_SCOPE')
    ck=pathlib.Path(tempfile.mkdtemp(prefix='f3-matrix-switch-',dir='/root'))
    for name,(data,meta) in old.items():
        f=ck/name;f.write_bytes(data);f.chmod(0o400)
    (ck/'metadata.json').write_text(json.dumps({k:[*v[1],OLD[k]] for k,v in old.items()},sort_keys=True))
    report=(json.dumps(verified,sort_keys=True,separators=(',',':'))+'\n').encode();(ck/'prior-audit.json').write_bytes(report)
    print('F3_PRIOR_PROTECTED_AUDIT_PASS',digest(report),json.dumps(verified),flush=True)
    print('CHECKPOINT',ck,flush=True)
    try:
        command('/usr/bin/systemctl','stop',*SOCKETS);no_roles()
        r=directory(ROOT,0)
        try:
            for name,h in {**OLD,**STABLE}.items():read(r,name,0,h)
        finally:os.close(r)
        now=int(time.time())
        grant=dict(version=2,scope='f3-layout-matrix',campaign=uuid.uuid4().hex,boot=BOOT,not_before=now-1,not_after=now+1799,matrix_sha256=prior['matrix_sha256'],worker_sha256=prior['worker_sha256'],supervisor_sha256=prior['supervisor_sha256'],cases=rows)
        new['grant.json']=(json.dumps(grant,sort_keys=True,separators=(',',':'))+'\n').encode()
        for name,data in new.items():replace(name,data,old[name][1])
        r=directory(ROOT,0)
        try:
            for name,data in new.items():read(r,name,0,digest(data))
            for name,h in STABLE.items():read(r,name,0,h)
        finally:os.close(r)
        command('/usr/bin/systemctl','start',SOCKETS[1],SOCKETS[2],SOCKETS[0]);idle_sockets(0);no_roles();need(pids()==before,'PRODUCTION_CHANGED')
    except BaseException:
        command('/usr/bin/systemctl','stop',*SOCKETS);no_roles()
        for name,(data,meta) in old.items():replace(name,data,meta)
        command('/usr/bin/systemctl','start',SOCKETS[1],SOCKETS[2],SOCKETS[0]);idle_sockets(0);print('F3_MATRIX_SWITCH_ROLLED_BACK',ck,flush=True);raise
    print('F3_MATRIX_GRANT_ACTIVE_NO_COMPUTE',grant['campaign'],grant['not_after'],flush=True)
if __name__=='__main__':main()
