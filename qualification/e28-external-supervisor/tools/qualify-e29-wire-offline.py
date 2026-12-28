"""Cross-language verification: actual Rust encoder and strict Python decoder on E28 data."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
T=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("wire",T/"e29-pair-wire.py")
wire=importlib.util.module_from_spec(spec);spec.loader.exec_module(wire)
data=Path(sys.argv[1]);binary=Path(sys.argv[2])
cases=json.loads((T.parent/"fixtures/e28-stage3-v1.json").read_bytes())["cases"]
assert len(cases)==16
total=0
for c in cases:
    b,m,k=c["shape"];tag=c["id"].rsplit("-b",1)[0]
    group=5 if c["alphabet"]=="ternary" else 3
    expected=dict(case_id=c["id"],campaign_nonce="1"*32,worker_sha256="4"*64,
                  manifest_sha256="4"*64,supervisor_sha256="4"*64,pci="00000000:01:00.0",
                  **{key:c[key] for key in ("packed_sha256","x_sha256","y_sha256")})
    args=[str(binary),str(data/(tag+".y.i64le")),str(b*m),str(m*((k+group-1)//group)),str(b*k),
          c["id"],c["packed_sha256"],c["x_sha256"],c["y_sha256"]]
    raw=subprocess.run(args,check=True,capture_output=True,timeout=10).stdout
    pair,outputs,result=wire.decode(raw.splitlines(keepends=True),expected,c)
    assert result["status"]=="PAIR_CONTRACT_VALIDATED_NOT_LIVE_QUALIFICATION"
    assert outputs[0]==outputs[1]==(data/(tag+".y.i64le")).read_bytes()[:b*m*8]
    total+=sum(map(len,outputs))
print("E29_RUST_TO_PYTHON_WIRE_PASS_SYNTHETIC_TIMING_NO_GPU",len(cases),total)
