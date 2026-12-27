#!/usr/bin/env python3
"""Generate ONLY fixed fixture tables in two isolated archives; no runtime changes."""
import argparse
import json
import runpy
from pathlib import Path
ROOT=Path(__file__).resolve().parent
M=runpy.run_path(str(ROOT/"stage2-metamorphic.py"))
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("loader",type=Path);ap.add_argument("supervisor",type=Path);args=ap.parse_args()
    def isolated(p):
        p=p.resolve()
        if not p.parent.name.startswith("e28-metamorphic-offline.") or p.name not in ("loader","supervisor"):
            raise ValueError("ISOLATED_ARCHIVE_REQUIRED")
        return p
    loader=isolated(args.loader);sup=isolated(args.supervisor)/"qualification/e28-external-supervisor"
    manifest=(ROOT.parent/"fixtures/e28-metamorphic-v1.json").read_bytes()
    if manifest!=M["canonical"]().encode():raise ValueError("MATRIX_DRIFT")
    cases,_=M["fixtures"]();entries={r["id"]:r for r in json.loads(manifest)["cases"]}
    pin=M["sha"](manifest);num=len(cases)
    def arr(xs):return ", ".join(str(x) for x in xs)
    w=['//! Fixed metamorphic candidate table; held source.',f'//! Manifest SHA256: {pin}.','use super::Fixture;',f'pub(super) static FIXTURES: [Fixture; {num}] = [']
    s=['//! Fixed metamorphic expected vectors; held source.',f'//! Manifest SHA256: {pin}.','use super::InlineCase;',f'pub(super) static CASES: [InlineCase; {num}] = [']
    for c in cases:
        e=entries[c.id];y=M["M"]["oracle"](c);digest=bytes.fromhex(e["y_sha256"])
        w.append(f'Fixture {{ id: "{c.id}", pentary: {str(c.kind=="pentary").lower()}, batch: {c.b}, rows: {c.m}, cols: {c.k}, x: &[{arr(c.x)}], w: &[{arr(c.w)}], y: &[{arr(y)}], x_hash: "{e["x_sha256"]}", w_hash: "{e["w_sha256"]}", packed_hash: "{e["packed_sha256"]}", y_hash: "{e["y_sha256"]}" }},')
        s.append(f'("{c.id}", [{", ".join(f"0x{b:02x}" for b in digest)}], &[{arr(y)}]),')
    w.append("];");s.append("];")
    lfile=loader/"optional/computing-ptx-sm75/src/bin/e28_worker_stage2/mod.rs"
    sfile=sup/"src/stage2_expected.rs";ipc=sup/"src/worker_ipc.rs"
    if '[Fixture; 122]' not in lfile.read_text() or '[InlineCase; 122]' not in sfile.read_text():raise ValueError("BASE_TABLE")
    text=ipc.read_text()
    if text.count("assert_eq!(count, 122);")!=1:raise ValueError("BASE_TEST")
    def extend(path,olddecl,newdecl,rows):
        old=path.read_text()
        if not old.endswith("];\n"):raise ValueError("BASE_TABLE_END")
        path.write_text(old.replace(olddecl,newdecl,1)[:-3]+"\n"+"\n".join(rows[4:-1])+"\n];\n")
    extend(lfile,"[Fixture; 122]",f"[Fixture; {122+num}]",w)
    extend(sfile,"[InlineCase; 122]",f"[InlineCase; {122+num}]",s)
    ipc.write_text(text.replace("assert_eq!(count, 122);",f"assert_eq!(count, {122+num});"))
    print("E28_META_FIXED_TABLES_GENERATED_NO_GPU",num,pin)
if __name__=="__main__":main()
