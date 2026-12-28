#!/usr/bin/env python3
"""Independent offline checks for the E28 fixture registry, no device calls."""
from __future__ import annotations
import dataclasses
import hashlib
import json
import runpy
import struct
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parent
M=runpy.run_path(str(ROOT/"stage2-matrix.py"))
CASES=M["fixtures"]()
BY_ID={c.id:c for c in CASES}

class MatrixTest(unittest.TestCase):
    def test_manifest_reproducible(self):
        path=ROOT.parent/"fixtures/e28-matrix-v1.json"
        self.assertEqual(path.read_text(), M["canonical"]())
        manifest=json.loads(path.read_text())
        self.assertFalse(manifest["live_authorized"])
        self.assertFalse(manifest["production_ready"])
        self.assertEqual(len(manifest["cases"]),145)
        self.assertEqual(len(BY_ID),145)

    def test_goldens_and_stage1_receipt_pins(self):
        for name,expected in M["GOLDEN"].items():
            self.assertEqual(M["oracle"](BY_ID[name]),expected,name)
        self.assertEqual(M["entry"](BY_ID["e28-ternary-first"])["y_sha256"],
                         "c684e89b05e7006741978aaa987b4d88d0302adb6a1e21726b112eed40139eee")
        self.assertEqual(M["entry"](BY_ID["e28-pentary-extreme"])["y_sha256"],
                         "99180bbe3268562a380838e870a57c4a17511db7a1a5ac9d37a164735a03bb85")
        self.assertEqual([c.id for c in CASES if c.witness=="stage1-pass"],
                         ["e28-ternary-first","e28-pentary-extreme"])

    def test_packed_roundtrip_and_zero_tail(self):
        for c in CASES:
            base,group,offset=M["spec"](c.kind)
            payload=M["pack"](c)
            stride=(c.k+group-1)//group
            self.assertEqual(len(payload),c.m*stride)
            decoded=[]
            for row in range(c.m):
                digits=[]
                for code in payload[row*stride:(row+1)*stride]:
                    self.assertLess(code,base**group)
                    for _ in range(group):
                        value=code%base-offset
                        digits.append(value)
                        code//=base
                self.assertTrue(all(v==0 for v in digits[c.k:]))
                decoded.extend(digits[:c.k])
            self.assertEqual(tuple(decoded),c.w,c.id)

    def test_exact_output_crosscheck_and_batch_independence(self):
        for c in CASES:
            xs=[c.x[i*c.k:(i+1)*c.k] for i in range(c.b)]
            ws=[c.w[i*c.k:(i+1)*c.k] for i in range(c.m)]
            expected=tuple(sum(a*b for a,b in zip(x,w)) for x in xs for w in ws)
            self.assertEqual(M["oracle"](c),expected,c.id)
            actual=b"".join(struct.pack("<q",v) for v in expected)
            self.assertEqual(M["entry"](c)["y_sha256"],hashlib.sha256(actual).hexdigest())
            # Concatenate independent per-row products (no reliance on GPU path).
            self.assertEqual(expected,tuple(v for x in xs for v in M["oracle"](
                dataclasses.replace(c,b=1,x=tuple(x)))))
            self.assertLessEqual(M["entry"](c)["expected_device_bytes_with_canaries"], M["CAP"])

    def test_metamorphic(self):
        for c in CASES:
            if c.k==0: continue
            base,group,offset=M["spec"](c.kind)
            y=M["oracle"](c)
            neg=dataclasses.replace(c,w=tuple(-v for v in c.w))
            self.assertEqual(M["oracle"](neg),tuple(-v for v in y),c.id)
            cut=c.k//2
            def split(lo,hi):
                return dataclasses.replace(c,k=hi-lo,
                    x=tuple(v for i in range(c.b) for v in c.x[i*c.k+lo:i*c.k+hi]),
                    w=tuple(v for i in range(c.m) for v in c.w[i*c.k+lo:i*c.k+hi]))
            self.assertEqual(y,tuple(a+b for a,b in zip(M["oracle"](split(0,cut)),M["oracle"](split(cut,c.k)))))
            padded=dataclasses.replace(c,k=c.k+1,
                x=tuple(v for i in range(c.b) for v in (*c.x[i*c.k:(i+1)*c.k],127)),
                w=tuple(v for i in range(c.m) for v in (*c.w[i*c.k:(i+1)*c.k],0)))
            self.assertEqual(M["oracle"](padded),y,c.id)

    def test_full_output_validation_fails_closed(self):
        verify=M["verify_output"]
        c=BY_ID["e28-ternary-first"]
        raw=M["i64"](M["oracle"](c))
        verify(c.id,raw)
        for invalid in (raw[:-1],raw+b"\x00"):
            with self.assertRaisesRegex(ValueError,"RESULT_LENGTH_MISMATCH"): verify(c.id,invalid)
        with self.assertRaisesRegex(ValueError,"RESULT_VALUE_MISMATCH"):
            verify(c.id,bytes([raw[0]^1])+raw[1:])
        with self.assertRaisesRegex(ValueError,"UNKNOWN_CASE"): verify("not-a-case",raw)
        # Large output evidence is full raw bytes, never hash-only.
        large=BY_ID["s1-k1-all-pentary"]
        self.assertIsNone(M["entry"](large)["expected_values"])
        verify(large.id,M["i64"](M["oracle"](large)))

    def test_edges_and_negative_requirements(self):
        for kind in ("ternary","pentary"):
            for n in M["EDGE"]:
                for axis in ("b","m","k"):
                    self.assertIn(f"s2-{kind}-{axis}{n}",BY_ID)
            base,group,_=M["spec"](kind)
            self.assertEqual(BY_ID[f"s1-exhaustive-codes-{kind}"].m,base**group)
            self.assertEqual(BY_ID[f"s1-k1-all-{kind}"].b,256)
        for n in M["NEGATIVE"]:
            self.assertEqual(n["real_gpu_launches_in_offline_fixture"],0)
        c=BY_ID["e28-ternary-first"]
        for bad in (dataclasses.replace(c,x=c.x[:-1]),dataclasses.replace(c,w=(2,)+c.w[1:]),
                    dataclasses.replace(c,x=(128,)+c.x[1:])):
            with self.assertRaises(ValueError): M["oracle"](bad)

if __name__=="__main__": unittest.main()
