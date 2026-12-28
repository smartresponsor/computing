#!/usr/bin/python3
"""Fixed read-only NVIDIA sensor role. Profile is held, no GPU workload."""
import hashlib,json,os,pathlib,select,socket,subprocess,sys,time,runpy
ROOT=pathlib.Path(__file__).resolve().parent
R=runpy.run_path(str(ROOT/"stage2-worker-role.py"));P=R["P"];W=R["W"];need=W["need"]
S=runpy.run_path(str(ROOT/"sensor-contract.py"))
F=runpy.run_path(str(ROOT/"stage0-preflight.py"))
LIVE_SENSOR_ROLE_ENABLED=False
NVIDIA="/usr/bin/nvidia-smi"
def ac():
    need(any((p/"type").is_file() and (p/"type").read_text().strip()=="Mains" and (p/"online").read_text().strip()=="1" for p in pathlib.Path("/sys/class/power_supply").iterdir()),"AC_LOST")
def fixed_query(args,deadline):
    p=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=min(5,R["left"](deadline)),check=False,env={"PATH":"/usr/bin:/bin","LC_ALL":"C","TZ":"UTC","CUDA_VISIBLE_DEVICES":""})
    need(p.returncode==0 and not p.stderr and 0<len(p.stdout)<=65536,"GPU_QUERY_FAULT");return p.stdout
def snapshot(deadline):
    ac()
    xml=fixed_query([NVIDIA,"-i","0000:01:00.0","-q","-x"],deadline)
    cap=fixed_query([NVIDIA,"-i","0000:01:00.0","--query-gpu=compute_cap","--format=csv,noheader,nounits"],deadline)
    g=F["gpu_snapshot"](xml,cap.decode("ascii"))
    need(g["driver"]=="620.73.04" and g["cuda"]=="13.5","DRIVER_DRIFT")
    need(g["temperature_c"]<75 and g["utilization_pct"]==0 and g["vram_total_mib"]>=4000 and g["vram_free_mib"]>=1024,"IDLE_MARGIN")
    need(g["throttle_flags"] and not any(v=="Active" and any(k in name for k in ("power_cap","thermal","power_brake")) for name,v in g["throttle_flags"].items()),"THROTTLE")
    need(all(p["type"]=="G" and pathlib.Path(p["name"] or "").name in ("Xorg","Xwayland") for p in g["processes"]),"GPU_PROCESS")
    return g,{"xml_sha256":hashlib.sha256(xml).hexdigest(),"cap_sha256":hashlib.sha256(cap).hexdigest()}
def serve(s):
    wit=R["role_context"]("sensor");need(P["peer_uid"](s)==P["uid"]("coordinator"),"PRIVATE_PEER")
    d=time.monotonic()+18;q=R["recv"](s,d);need(q.get("op")=="sensor-bind","SENSOR_BIND")
    m=R["manifest"]();W["bind"](dict(q,op="worker-bind"),m,W["registry"]())
    baseline,pins=snapshot(d)
    send=R["send"];recv=R["recv"];n=q["nonce"]
    send(s,{"status":"SENSOR_READY","nonce":n,"witness":wit,"baseline":baseline,"baseline_hashes":pins},d)
    need(recv(s,d)=={"op":"start","nonce":n},"SENSOR_START")
    need(R["manifest"]()==m,"GRANT_DRIFT")
    child=subprocess.Popen(S["ARGS"],stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0,env={"PATH":"/usr/bin:/bin","LC_ALL":"C","TZ":"UTC","CUDA_VISIBLE_DEVICES":""})
    frames=bytearray();pending=bytearray();stopped=False;member=P["proc"](child.pid)
    need(member and member["uid"]==wit["member"]["uid"] and member["cgroup"]==wit["member"]["cgroup"],"SENSOR_CHILD_SCOPE")
    try:
        send(s,{"status":"SENSOR_STARTED","nonce":n,"child":member},d)
        while True:
            ready,_,_=select.select([s,child.stdout],[],[],min(.2,R["left"](d)))
            if s in ready:
                need(recv(s,d)=={"op":"stop","nonce":n},"SENSOR_STOP");stopped=True;break
            if child.stdout in ready:
                b=os.read(child.stdout.fileno(),4096);need(b,"SENSOR_EOF")
                frames.extend(b);pending.extend(b);need(len(frames)<65536 and len(pending)<4096,"SENSOR_CAP")
                while b"\n" in pending:
                    line,_,tail=pending.partition(b"\n");pending=bytearray(tail)
                    # Recheck every raw sample at source, then coordinator also checks.
                    ac();S["project_sample"](line,baseline)
                    send(s,{"status":"SENSOR_SAMPLE","nonce":n,"raw_hex":(line+b"\n").hex()},d)
            need(child.poll() is None,"SENSOR_EARLY_EXIT")
    finally:
        if child.poll() is None:child.terminate()
        try:child.wait(timeout=1)
        except subprocess.TimeoutExpired:child.kill();child.wait(timeout=1)
        if child.stdout:child.stdout.close()
        if child.stderr:child.stderr.close()
    need(stopped,"SENSOR_NOT_STOPPED")
    # Idle-return is a separate read-only witness after the worker is reaped.
    time.sleep(.3)
    final,final_pins=snapshot(d)
    need(final["vram_used_mib"]<=baseline["vram_used_mib"] and final["utilization_pct"]==0,"IDLE_RETURN")
    send(s,{"status":"SENSOR_TERMINAL_PENDING_OUTER_CLEANUP","nonce":n,"witness":wit,"child":member,"baseline":baseline,"final":final,"final_hashes":final_pins,"raw_sha256":hashlib.sha256(frames).hexdigest(),"complete_frames":frames.count(b"\n"),"partial_tail":bytes(pending).hex()},d)
def main():
    if not LIVE_SENSOR_ROLE_ENABLED:raise SystemExit("LIVE_SENSOR_ROLE_DISABLED")
    need(sys.argv[1:]==["--serve"],"FIXED_MODE")
    with socket.socket(fileno=os.dup(0)) as s:serve(s)
if __name__=="__main__":main()

