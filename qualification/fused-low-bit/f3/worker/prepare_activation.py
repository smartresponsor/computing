#!/usr/bin/env python3
"""Prepare exact owner-controlled four-pair pilot, never install or execute."""
import ast,hashlib,json,shutil,sys
from pathlib import Path
def sha(p):return hashlib.file_digest(p.open("rb"),"sha256").hexdigest()
def replace(s,a,b):
    if s.count(a)!=1:raise ValueError("SOURCE_DRIFT "+a[:90])
    return s.replace(a,b)
def main():
    held,out=map(Path,sys.argv[1:])
    old=Path("/home/alex/smartresponse/m5-real-gpu.xsZi55")
    prior_pins=json.loads((old/"profile-pins.json").read_bytes())
    out.mkdir(mode=0o700)
    for f in held.iterdir():shutil.copyfile(f,out/f.name)
    for name,flag in [("stage2-worker-role.py","LIVE_ROLE_PROFILE_ENABLED"),("stage2-coordinator.py","LIVE_COORDINATOR_PROFILE_ENABLED"),("stage2-sensor-role.py","LIVE_SENSOR_ROLE_ENABLED")]:
        p=out/name;p.write_text(replace(p.read_text(),flag+"=False",flag+"=True"))
    # The separate candidate directory is not the root-owned runtime path.
    pins={f.name:sha(f) for f in out.iterdir()}
    active_old={n:prior_pins[n] for n in pins if n!="cases.json"}
    active_old["grant.json"]="c40130297ce6f239c21e9517a9306c1a43c606820d990b02b009830abd78cbb0"
    stable={n:h for n,h in active_old.items() if n in pins and pins[n]==h}
    stable["stage2-private-worker-relay.py"]="86f31299d4d247d1e1cc54ae74582d3ae30da79cd59e3491959a16a73d92596f"
    changed={n:h for n,h in pins.items() if n not in stable and n!="cases.json"}
    old_changed={n:active_old[n] for n in changed};old_changed["grant.json"]=active_old["grant.json"]
    p=old/"owner-switch-m5-real-v2.py"
    if sha(p)!="3ae512754b6afe584286c9dc303abd6284f0652307d17d0b9a1684a023641ca1":raise ValueError("SWITCH_BASE")
    s=p.read_text()
    for key,value in [("SRC",f'pathlib.Path({str(out)!r})'),("OLD",repr(old_changed)),("NEW",repr(changed)),("STABLE",repr(stable)),("CASE_SHA",repr(pins["cases.json"]))]:
        lines=s.splitlines();idx=[i for i,l in enumerate(lines) if l.startswith(key+"=")]
        if len(idx)!=1:raise ValueError("SWITCH_FIELD "+key)
        lines[idx[0]]=key+"="+value;s="\n".join(lines)+"\n"
    s=s.replace('"""Owner-only exact real B1 campaign switch; no compute or runtime restart."""','"""Owner-only F3 four-pair pilot switch, no compute or production service restart."""')
    s=replace(s,'["--activate-m5-real-three-pairs"]','["--activate-f3-four-pairs"]')
    start=s.index('    prior=json.loads(old["grant.json"][0])')
    end=s.index('    need(old["stage2-worker"][1]',start)
    # Reconcile previous completed M5 protected ledger and exact saved artifacts
    # BEFORE stopping any socket. An old failed unit is not success evidence.
    s=s[:start]+'''    prior=json.loads(old["grant.json"][0])
    need(prior["version"]==2 and prior["scope"]=="m5-real-pair-pilot" and prior["campaign"]=="e0d57e6637b24805a1dbab005c1a8568" and prior["boot"]==BOOT and len(prior["cases"])==3 and prior["not_after"]<=time.time(),"PRIOR_GRANT")
    receipt_path=pathlib.Path("/home/alex/smartresponse/.worktrees/computing-fused-low-bit-20261228/qualification/m5-real-operator-b1/gpu-pilot-receipt.json")
    q=directory(receipt_path.parent,1000)
    try:audit=json.loads(read(q,receipt_path.name,1000,"caef2edc6a6f42149c73f33a8faa43017159693ccba0072f3ac78c1db56defe6",cap=1000000)[0])
    finally:os.close(q)
    need(audit["grant"]==prior and audit["grant_sha256"]==OLD["grant.json"] and audit["gpu_launches"]==6 and len(audit["rows"])==3,"PRIOR_CLIENT_AUDIT")
    state=pathlib.Path("/var/lib/aeqh-e28-coordinator")/prior["campaign"]
    for i,row in enumerate(audit["rows"]):
        n=row["pair"]["campaign_nonce"];case=prior["cases"][i]
        need(row["index"]==i and row["all_i64_and_reconstructed_f32_exact"] is True,"PRIOR_EXACT")
        need(json_state(state/f"{i}.begin")=={"fixture":case["fixture"],"repeat":case["repeat"],"nonce":n} and json_state(state/f"{i}.terminal")=={"nonce":n,"status":"VERIFIED_PASS"},"PRIOR_LEDGER")
        fd=directory(state/f"case-{i}",989)
        try:
            for name,key in [("numeric-receipt.json","numeric_receipt_sha256"),("pair-wire.raw","wire_sha256"),("pair-timing.json","timing_sha256"),("supervisor.log","supervisor_log_sha256"),("sensor.raw","sensor_sha256")]:
                read(fd,name,989,row[key],cap=1000000)
            for mode in ("cold","warm"):read(fd,f"actual-{mode}.i64le",989,case["output_sha256"],cap=1000000)
            result=json.loads(read(fd,"receipt.json",989,cap=1000000)[0])
            need(result["live_authorized"] is True and result["nonce"]==n and result["fixture"]==case["fixture"] and result["repeat"]==case["repeat"] and result["output_sha256"]==[case["output_sha256"]]*2 and result["worker_cleanup"] in ("empty","removed") and result["sensor_cleanup"] in ("empty","removed"),"PRIOR_PROTECTED_RECEIPT")
        finally:os.close(fd)
    registry=json.loads(new["e28-matrix-v1.json"])["cases"]
    need(len(registry)==16 and rows==[dict(fixture=c["id"],repeat=1,output_sha256=c["y_sha256"]) for c in registry[:4]] and all(c["shape"]==[1,576,1536] for c in registry[:4]),"F3_PILOT_SCOPE")
'''+s[end:]
    s=replace(s,'idle_sockets(46);no_roles()','idle_sockets(3);no_roles()')
    s=replace(s,'scope="m5-real-pair-pilot"','scope="f3-layout-pilot"')
    s=replace(s,'prefix="m5-real-switch-"','prefix="f3-layout-switch-"')
    s=s.replace("M5_REAL_SWITCH_ROLLED_BACK","F3_SWITCH_ROLLED_BACK").replace("M5_REAL_GPU_GRANT_ACTIVE_NO_COMPUTE","F3_GPU_GRANT_ACTIVE_NO_COMPUTE")
    ast.parse(s)
    (out.parent/"owner-switch-f3.py").write_text(s)
    # Bootstrap client inherits exact M5 cooling, timeout, protected transport,
    # no-retry and cleanup checks. Bind only the new four-case manifest.
    p=old/"profile/run-m5-real-case.py"
    if sha(p)!=prior_pins["run-m5-real-case.py"]:raise ValueError("CLIENT_BASE")
    s=p.read_text()
    start=s.index("CASES_SHA=");end=s.index("def sha(",start)
    s=s[:start]+f'CASES_SHA={pins["cases.json"]!r}\nPROFILE={ {n:h for n,h in pins.items() if n not in ("cases.json","stage2-worker","stage2-supervisor")}!r}\n'+s[end:]
    s=replace(s,'(["0"],["1"],["2"])','(["0"],["1"],["2"],["3"])')
    s=replace(s,'m["scope"]=="m5-real-pair-pilot"','m["scope"]=="f3-layout-pilot"')
    s=s.replace("GPU_E29_PAIR_PASS_NOT_FULL_QUALIFICATION","GPU_F3_PAIR_PASS_NOT_FULL_QUALIFICATION").replace("M5_REAL_GPU_PAIR_PASS","F3_GPU_PAIR_PASS")
    ast.parse(s);(out/"run-f3-case.py").write_text(s)
    for f in out.iterdir():f.chmod(0o500 if f.name in ("stage2-worker","stage2-supervisor") else 0o400)
    (out.parent/"owner-switch-f3.py").chmod(0o400)
    result={"status":"F3_ACTIVATION_PACKAGE_PREPARED_NOT_AUTHORIZED","max_pairs":4,"max_gpu_launches":8,"profile":str(out),"owner_switch_sha256":sha(out.parent/"owner-switch-f3.py"),"profile_pins":{f.name:sha(f) for f in out.iterdir()},"old_changed":old_changed,"stable":stable,"live_authorized":False}
    (out.parent/"activation-receipt.json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print(json.dumps(result,sort_keys=True,indent=2))
if __name__=="__main__":main()
