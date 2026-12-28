"""Extracted exact Stage1 sensor validation; no driver activation."""
import datetime as dt, math, re
LIVE_SENSOR_ENABLED=False
NVIDIA="/usr/bin/nvidia-smi"
ARGS = [NVIDIA, "--id=00000000:01:00.0",
        "--query-gpu=timestamp,pci.bus_id,compute_cap,temperature.gpu,power.draw,memory.used,utilization.gpu,clocks_event_reasons.sw_power_cap,clocks_event_reasons.hw_slowdown,clocks_event_reasons.hw_thermal_slowdown,clocks_event_reasons.hw_power_brake_slowdown,clocks_event_reasons.sw_thermal_slowdown",
        "--format=csv,noheader,nounits", "--loop-ms=20"]

def need(ok,why):
    if not ok:raise RuntimeError(why)

def project_sample(line, baseline):
    fields=[v.strip() for v in line.decode("ascii").split(",")]
    need(len(fields)==12,"STAGE1_SENSOR_FIELD_COUNT")
    def num(v):
        need(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?",v),"SENSOR_NUMBER")
        n=float(v)
        need(math.isfinite(n),"SENSOR_NONFINITE")
        return n
    temp,power,used,util=map(num,fields[3:7])
    need(temp<75 and temp-baseline["temperature_c"]<10,"THERMAL_STOP")
    need(power<=baseline["power_limit_w"] and used<=baseline["vram_used_mib"]+1024 and 0<=util<=100,"RESOURCE_STOP")
    need(all(v=="Not Active" for v in fields[7:]),"THROTTLE_STOP")
    return (", ".join(fields[:4])+"\n").encode("ascii")

class RequestedSensor:
    """Validate every native frame; return only a newer fresh sample for an explicit request."""
    def __init__(self):
        self.latest=None
        self.last_timestamp=None
        self.last_arrival=None
        self.last_forward_timestamp=None
        self.received=0
        self.forwarded=0

    def ingest(self,line,baseline,now,wall):
        projected=project_sample(line,baseline)
        fields=projected.decode("ascii").strip().split(", ")
        need(fields[1]=="00000000:01:00.0" and fields[2]=="7.5","SENSOR_IDENTITY")
        ts=dt.datetime.strptime(fields[0],"%Y/%m/%d %H:%M:%S.%f").replace(tzinfo=dt.timezone.utc).timestamp()
        need(-.005<=wall-ts<=.200,"SENSOR_TIMESTAMP_STALE")
        if self.last_timestamp is not None:
            need(0<ts-self.last_timestamp<=.200 and now-self.last_arrival<=.200,"SENSOR_RAW_GAP")
        self.last_timestamp=ts
        self.last_arrival=now
        self.latest=(projected,ts)
        self.received+=1

    def take(self,now,wall):
        if self.latest is None:return None
        projected,ts=self.latest
        if ts==self.last_forward_timestamp:return None
        need(-.005<=wall-ts<=.200 and now-self.last_arrival<=.200,"SENSOR_FORWARD_STALE")
        self.last_forward_timestamp=ts
        self.forwarded+=1
        return projected

def validate_sensor_capture(sensor_wire,received,baseline):
    # Independently check raw custody without changing any stored byte.
    # A trailing partial frame is preserved but not counted as a sample.
    need(isinstance(sensor_wire,bytearray) and 0<len(sensor_wire)<65536,"SENSOR_CAPTURE_TYPE_OR_SIZE")
    frames=sensor_wire.split(b"\n")[:-1]
    need(len(frames)==received and received>0,"SENSOR_CAPTURE_COUNT_MISMATCH")
    previous=None
    for line in frames:
        projected=project_sample(line,baseline)
        fields=projected.decode("ascii").strip().split(", ")
        need(fields[1]=="00000000:01:00.0" and fields[2]=="7.5","SENSOR_CAPTURE_IDENTITY")
        timestamp=dt.datetime.strptime(fields[0],"%Y/%m/%d %H:%M:%S.%f")
        if previous is not None:need(0<(timestamp-previous).total_seconds()<=.200,"SENSOR_CAPTURE_GAP")
        previous=timestamp
    return len(frames)

if __name__=="__main__":raise SystemExit("LIVE_SENSOR_DISABLED")
