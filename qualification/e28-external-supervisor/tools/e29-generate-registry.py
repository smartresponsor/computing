"""Generate identical bounded E28 Stage3 cases for the distinct, held E29 binary."""
import hashlib
import json
from pathlib import Path
import struct
import sys

manifest,data,out=map(Path,sys.argv[1:])
raw_manifest=manifest.read_bytes()
assert hashlib.sha256(raw_manifest).hexdigest()=="e0de07f36eb16543e3f4f43b9ca34ff8610c764e99778f376c0e5b269573433a"
cases=json.loads(raw_manifest)["cases"]
assert len(cases)==len({c["id"] for c in cases})==16
lines=["//! Fixed independent E28 Stage 3 registry for E29; no device work.",
       "use super::Fixture;","use std::sync::OnceLock;",
       "struct Spec { id: &'static str, pentary: bool, b:usize,m:usize,k:usize, x_hash:&'static str,w_hash:&'static str,packed_hash:&'static str,y_hash:&'static str,y:&'static [i64] }",
       "static CACHE: [OnceLock<Fixture>; 16] = [const { OnceLock::new() };16];",
       "static SPECS: [Spec;16] = ["]
for c in cases:
    b,m,k=c["shape"];tag=c["id"].rsplit("-b",1)[0]
    raw=(data/(tag+".y.i64le")).read_bytes()
    assert len(raw)==4*m*8
    raw=raw[:b*m*8]
    assert hashlib.sha256(raw).hexdigest()==c["y_sha256"]
    values=", ".join(str(x[0]) for x in struct.iter_unpack("<q",raw))
    lines.append(f'Spec {{ id:"{c["id"]}", pentary:{str(c["alphabet"]=="pentary").lower()},b:{b},m:{m},k:{k},x_hash:"{c["x_sha256"]}",w_hash:"{c["w_sha256"]}",packed_hash:"{c["packed_sha256"]}",y_hash:"{c["y_sha256"]}",y:&[{values}] }},')
lines+=[" ];",
        'fn next(seed: &mut u64)->u8 { *seed ^= *seed << 13; *seed ^= *seed >> 7; *seed ^= *seed << 17; seed.to_le_bytes()[0] }',
        'pub(super) fn output_hash(id:&str)->Option<&\'static str> { SPECS.iter().find(|s|s.id==id).map(|s|s.y_hash) }',
        'pub(super) fn fixture(id:&str)->Option<Fixture> { let i=SPECS.iter().position(|s|s.id==id)?; let v=&SPECS[i]; Some(*CACHE[i].get_or_init(|| { let mut seed=20_261_220_u64; let base=if v.pentary {5_u8} else {3}; let w:Vec<i8>=(0..v.m*v.k).map(|_| i8::try_from(next(&mut seed)%base).unwrap()-i8::try_from(base/2).unwrap()).collect(); let x:Vec<i8>=(0..v.b*v.k).map(|_|i8::from_ne_bytes([next(&mut seed)])).collect(); Fixture {id:v.id,pentary:v.pentary,batch:v.b,rows:v.m,cols:v.k,x:Box::leak(x.into_boxed_slice()),w:Box::leak(w.into_boxed_slice()),y:v.y,x_hash:v.x_hash,w_hash:v.w_hash,packed_hash:v.packed_hash,y_hash:v.y_hash} })) }',
        '#[cfg(test)] pub(super) fn ids()->impl Iterator<Item=&\'static str> { SPECS.iter().map(|s|s.id) }']
out.write_text("\n".join(lines)+"\n")
