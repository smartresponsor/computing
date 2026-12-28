#!/usr/bin/env python3
"""CPU-only negative fixtures for the E29 pair receipt contract."""
import copy
import importlib.util
import json
from pathlib import Path
import sys
import unittest

TOOLS = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("e29",TOOLS/"e29-timing-contract.py")
e29 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e29)
DATA = Path(sys.argv.pop(1))
CASES = json.loads((TOOLS.parent/"fixtures/e28-stage3-v1.json").read_bytes())["cases"]

def valid(case):
    b,m,k=case["shape"]
    tag=case["id"].rsplit("-b",1)[0]
    raw=(DATA/(tag+".y.i64le")).read_bytes()[:b*m*8]
    w=m*((k+(4 if case["alphabet"]=="ternary" else 2))//(5 if case["alphabet"]=="ternary" else 3))
    guard=b*m*8+64
    identity=dict(case_id=case["id"],campaign_nonce="1"*32,worker_sha256="2"*64,
                  manifest_sha256="3"*64,supervisor_sha256="4"*64,pci="00000000:01:00.0",
                  **{key:case[key] for key in ("packed_sha256","x_sha256","y_sha256")})
    steps=[]
    for i, mode in enumerate(("cold","warm")):
        steps.append(dict(mode=mode,iteration=i+1,api_wall_ns=1000,output_sha256=case["y_sha256"],
                          launches=i+1,guard_checks=i+1,weight_uploads=1,allocs=3-i,frees=2,
                          h2d_bytes=b*k+guard+(w if i==0 else 0),d2h_bytes=guard,retained_bytes=w,
                          **{key:100 for key in e29.PHASES}))
    pair=dict(**identity,schema=1,host_prepare_ns=100,context_init_ns=100,release_weights_ns=100,
              close_ns=100,pair_wall_ns=3000,steps=steps,final_live_bytes=0,release_count=1)
    return pair,identity,case,[raw,raw]

class Contract(unittest.TestCase):
    def test_all_registered_shapes(self):
        for case in CASES:
            with self.subTest(case=case["id"]):
                self.assertEqual(e29.validate_pair(*valid(case))["unattributed_ns"],600)

    def test_negative_mutations(self):
        for path,value in (
            (("schema",),True),(("case_id",),"other"),(("campaign_nonce",),"9"*32),
            (("worker_sha256",),"5"*64),(("pci",),"other"),
            (("pair_wall_ns",),0),(("pair_wall_ns",),e29.PAIR_LIMIT_NS+1),
            (("pair_wall_ns",),2000),(("host_prepare_ns",),-1),(("close_ns",),True),
            (("final_live_bytes",),1),(("release_count",),0),
            (("steps",0,"mode"),"warm"),(("steps",1,"iteration"),1),
            (("steps",0,"launches"),2),(("steps",1,"guard_checks"),1),
            (("steps",1,"weight_uploads"),2),(("steps",1,"allocs"),3),
            (("steps",0,"frees"),1),(("steps",0,"h2d_bytes"),0),
            (("steps",1,"d2h_bytes"),0),(("steps",0,"retained_bytes"),0),
            (("steps",0,"h2d_ns"),-1),(("steps",0,"alloc_ns"),1000),
            (("steps",0,"output_sha256"),"0"*64),
        ):
            with self.subTest(path=path,value=value):
                args=valid(CASES[0]);target=args[0]
                for key in path[:-1]:
                    target=target[key]
                target[path[-1]]=value
                with self.assertRaises(ValueError):
                    e29.validate_pair(*args)

    def test_extra_missing_reordered_and_corrupt_outputs(self):
        for variant in ("extra","missing","reordered","duplicate","truncated","corrupt","third"):
            with self.subTest(variant=variant):
                pair,identity,case,raw=valid(CASES[0])
                if variant=="extra":pair["extra"]=1
                elif variant=="missing":del pair["steps"][0]["alloc_ns"]
                elif variant=="reordered":pair["steps"].reverse()
                elif variant=="duplicate":pair["steps"][1]=copy.deepcopy(pair["steps"][0])
                elif variant=="truncated":raw[1]=raw[1][:-1]
                elif variant=="corrupt":raw[1]=bytes([raw[1][0]^1])+raw[1][1:]
                else:raw.append(raw[0])
                with self.assertRaises(ValueError):e29.validate_pair(pair,identity,case,raw)

if __name__=="__main__":unittest.main(verbosity=2)
