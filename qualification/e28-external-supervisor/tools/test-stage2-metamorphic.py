#!/usr/bin/env python3
"""Offline tests; synthetic receipt data has no hardware evidentiary value."""
import copy
import runpy
import unittest
from pathlib import Path
M=runpy.run_path(str(Path(__file__).resolve().parent/"stage2-metamorphic.py"))
class MetamorphicTest(unittest.TestCase):
    def setUp(self):
        self.cs,self.rs=M["fixtures"]()
        oracle=M["M"]["oracle"];i64=M["M"]["i64"]
        self.mock=[dict(fixture=c.id,repeat=r,output_i64le=i64(oracle(c)).hex(),output_sha256=M["sha"](i64(oracle(c))),status="GPU_STAGE2_CASE_PASS_NOT_FULL_QUALIFICATION",live_authorized=True,worker_cleanup="removed",sensor_cleanup="removed",coordinator_cleanup="removed") for c in self.cs for r in range(1,4)]
    def test_manifest(self):
        self.assertEqual(M["canonical"](),(Path(__file__).resolve().parent.parent/"fixtures/e28-metamorphic-v1.json").read_text())
        m=M["manifest"]()
        self.assertFalse(m["live_authorized"]);self.assertFalse(m["production_ready"])
        self.assertEqual(len(m["cases"]),30);self.assertEqual(len(m["relations"]),18)
    def test_synthetic_relation_verifier(self):
        out=M["verify_outputs"](self.mock)
        self.assertEqual((out["runs"],out["relation_repeats"]),(90,54))
    def test_reject_incomplete_duplicate_corruption_cleanup_and_no_authority(self):
        samples=[self.mock[:-1],self.mock+[self.mock[0]]]
        for key,val in (("output_i64le","00"),("output_sha256","00"*32),("worker_cleanup","unknown"),("live_authorized",False),("repeat",4)):
            bad=copy.deepcopy(self.mock);bad[0][key]=val;samples.append(bad)
        for bad in samples:
            with self.assertRaises(ValueError):M["verify_outputs"](bad)
    def test_relation_checker_does_not_accept_neighbor_changes(self):
        outs={c.id:M["M"]["oracle"](c) for c in self.cs}
        for r in self.rs:
            M["check_relation"](r,outs)
            bad=dict(outs);p=r["parts"][0];v=bad[p];bad[p]=(v[0]+1,)+v[1:]
            with self.assertRaises(ValueError):M["check_relation"](r,bad)
if __name__=="__main__":unittest.main()
