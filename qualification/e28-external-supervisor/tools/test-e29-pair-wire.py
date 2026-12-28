"""Test all registered shapes, strict framing and full output custody."""
import importlib.util
import json
from pathlib import Path
import sys
import unittest

T=Path(__file__).resolve().parent
def load(name,file):
    spec=importlib.util.spec_from_file_location(name,T/file)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
wire=load("wire","e29-pair-wire.py")
fixtures=load("fixture","test-e29-timing-contract.py")
cases=fixtures.CASES

def encode(pair,raw):
    head=" ".join(["PAIR1",*(pair[k] for k in wire.contract.IDENTITY),*(str(pair[k]) for k in wire.PAIR_NUMBERS)])
    frames=[(head+"\n").encode()]
    for step,actual in zip(pair["steps"],raw,strict=True):
        frames.append((" ".join(["STEP1",step["mode"],str(step["iteration"]),str(step["api_wall_ns"]),step["output_sha256"],
                                 *(str(step[k]) for k in wire.STEP_NUMBERS)])+"\n").encode())
        frames.append(f"DATA1 {step['mode']} {len(actual)//8} {actual.hex()}\n".encode())
    return frames

class Wire(unittest.TestCase):
    def test_all_cases(self):
        for c in cases:
            with self.subTest(case=c["id"]):
                pair,expected,case,outputs=fixtures.valid(c)
                decoded,raw,result=wire.decode(encode(pair,outputs),expected,case)
                self.assertEqual(decoded,pair)
                self.assertEqual(raw,outputs)
                self.assertEqual(result["status"],"PAIR_CONTRACT_VALIDATED_NOT_LIVE_QUALIFICATION")
    def test_mutations(self):
        for name in ("extra","missing","reorder","duplicate","trailing","no_lf","nul","uppercase","bad_count","extra_token","leading_zero","hex_flip","oversize","identity"):
            with self.subTest(name=name):
                pair,expect,case,raw=fixtures.valid(cases[0])
                frames=encode(pair,raw)
                if name=="extra":frames.append(frames[0])
                elif name=="missing":frames.pop()
                elif name=="reorder":frames[1],frames[3]=frames[3],frames[1]
                elif name=="duplicate":frames[4]=frames[2]
                elif name=="trailing":frames[4]+=b"x\n"
                elif name=="no_lf":frames[4]=frames[4][:-1]
                elif name=="nul":frames[0]=frames[0][:-1]+b"\0\n"
                elif name=="uppercase":frames[2]=frames[2].upper()
                elif name=="bad_count":frames[2]=frames[2].replace(b" 1024 ",b" 1025 ",1)
                elif name=="extra_token":frames[1]=frames[1][:-1]+b" 0\n"
                elif name=="leading_zero":frames[1]=frames[1].replace(b" cold 1 ",b" cold 01 ",1)
                elif name=="hex_flip":frames[4]=frames[4][:-2]+(b"1" if frames[4][-2:-1]!=b"1" else b"2")+b"\n"
                elif name=="oversize":frames[2]=b"x"*wire.MAX_DATA_BYTES+b"\n"
                else:frames[0]=frames[0].replace(b"1"*32,b"9"*32,1)
                with self.assertRaises(ValueError):wire.decode(frames,expect,case)

if __name__=="__main__":unittest.main(verbosity=2)
