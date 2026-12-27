#!/usr/bin/env python3
"""Generate fixed Stage 3 bindings in isolated archives, no runtime activation."""
import argparse
import hashlib
import json
import struct
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def replace(s,a,b):
    if s.count(a)!=1:raise ValueError(f"SOURCE_DRIFT {a[:80]}")
    return s.replace(a,b,1)
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("draft",type=Path);args=ap.parse_args();a=args.draft.resolve()
    if not a.name.startswith("e28-stage3-offline."):raise ValueError("ISOLATED_ONLY")
    l=a/"loader/optional/computing-ptx-sm75/src/bin";s=a/"supervisor/qualification/e28-external-supervisor/src"
    manifest=json.loads((ROOT.parent/"fixtures/e28-stage3-v1.json").read_bytes());cases=manifest["cases"]
    if len(cases)!=16:raise ValueError("CASE_COUNT")
    # No huge source literals for logical weights. Deterministic bounded generation,
    # once per fixed case, with independent expected i64 arrays from the C oracle.
    out=['//! Fixed Stage 3 model-shaped cases. No device access here.','use super::Fixture;','use std::sync::OnceLock;',
         'struct Spec { id: &\'static str, pentary: bool, b:usize,m:usize,k:usize, x_hash:&\'static str,w_hash:&\'static str,packed_hash:&\'static str,y_hash:&\'static str,y:&\'static [i64] }',
         'static CACHE: [OnceLock<Fixture>; 16] = [const { OnceLock::new() };16];','static SPECS: [Spec;16] = [']
    expected=['//! Fixed Stage 3 independent expected results.','use super::InlineCase;','pub(super) static CASES: [InlineCase;16] = [']
    for c in cases:
        b,m,k=c["shape"];tag=c["id"].rsplit("-b",1)[0];raw=(a/"data"/(tag+".y.i64le")).read_bytes()[:b*m*8]
        if hashlib.sha256(raw).hexdigest()!=c["y_sha256"]:raise ValueError("Y_PIN")
        vals=", ".join(str(x[0]) for x in struct.iter_unpack("<q",raw))
        out.append(f'Spec {{ id:"{c["id"]}", pentary:{str(c["alphabet"]=="pentary").lower()},b:{b},m:{m},k:{k},x_hash:"{c["x_sha256"]}",w_hash:"{c["w_sha256"]}",packed_hash:"{c["packed_sha256"]}",y_hash:"{c["y_sha256"]}",y:&[{vals}] }},')
        dg=", ".join(f"0x{x:02x}" for x in bytes.fromhex(c["y_sha256"]))
        expected.append(f'("{c["id"]}", [{dg}], &[{vals}]),')
    out+=[' ];','fn next(seed: &mut u64)->u8 { *seed ^= *seed << 13; *seed ^= *seed >> 7; *seed ^= *seed << 17; seed.to_le_bytes()[0] }',
        'pub(super) fn fixture(id:&str)->Option<Fixture> { let i=SPECS.iter().position(|s|s.id==id)?; let v=&SPECS[i]; Some(*CACHE[i].get_or_init(|| { let mut seed=20_261_220_u64; let base=if v.pentary {5_u8} else {3}; let w:Vec<i8>=(0..v.m*v.k).map(|_| i8::try_from(next(&mut seed)%base).unwrap()-i8::try_from(base/2).unwrap()).collect(); let x:Vec<i8>=(0..v.b*v.k).map(|_|i8::from_ne_bytes([next(&mut seed)])).collect(); Fixture {id:v.id,pentary:v.pentary,batch:v.b,rows:v.m,cols:v.k,x:Box::leak(x.into_boxed_slice()),w:Box::leak(w.into_boxed_slice()),y:v.y,x_hash:v.x_hash,w_hash:v.w_hash,packed_hash:v.packed_hash,y_hash:v.y_hash} })) }',
        '#[cfg(test)] pub(super) fn ids()->impl Iterator<Item=&\'static str> { SPECS.iter().map(|s|s.id) }']
    expected+=[' ];']
    (l/"e28_worker_stage3").mkdir(exist_ok=True);(l/"e28_worker_stage3/mod.rs").write_text("\n".join(out)+"\n");(s/"stage3_expected.rs").write_text("\n".join(expected)+"\n")
    p=l/"e28-worker.rs";t=p.read_text()
    t=replace(t,"mod stage2;","mod stage2;\n#[path = \"e28_worker_stage3/mod.rs\"]\nmod stage3;\nconst STAGE3_FULL_SESSION: &str = \"e28-gold-stage3-model-held-v1\";\nconst STAGE3_MAX_VALUES: usize = 27648;")
    t=replace(t,"matches!(fields[0], FULL_SESSION | STAGE2_FULL_SESSION)","matches!(fields[0], FULL_SESSION | STAGE2_FULL_SESSION | STAGE3_FULL_SESSION)")
    t=replace(t,"let fixture = if matches!(fields[0], STAGE2_INLINE_SESSION | STAGE2_FULL_SESSION) {","let fixture = if fields[0] == STAGE3_FULL_SESSION { stage3::fixture(fields[1]) } else if matches!(fields[0], STAGE2_INLINE_SESSION | STAGE2_FULL_SESSION) {")
    t=replace(t,"full_frame(&result.output)?","if job.binding.starts_with(\"e28-gold-stage3-model-held-v1 \") { full_frame_bounded(&result.output, STAGE3_MAX_VALUES)? } else { full_frame(&result.output)? }")
    t=replace(t,"fn full_frame(output: &[i64]) -> Result<String, &'static str> {\n    if !(17..=FULL_MAX_VALUES).contains(&output.len()) {","fn full_frame(output: &[i64]) -> Result<String, &'static str> { full_frame_bounded(output, FULL_MAX_VALUES) }\nfn full_frame_bounded(output: &[i64], max:usize) -> Result<String, &'static str> {\n    if !(17..=max).contains(&output.len()) {")
    t=replace(t,"serve_owner_session(&mut input, &mut output, run_cuda, STAGE2_FULL_SESSION)\n    } else {","serve_owner_session(&mut input, &mut output, run_cuda, STAGE2_FULL_SESSION)\n    } else if std::env::args().skip(1).eq([\"--e28-stage3-full-candidate\"]) {\n        serve_owner_session(&mut input, &mut output, run_cuda, STAGE3_FULL_SESSION)\n    } else {")
    t=replace(t,'any(|arg| arg.starts_with("--e28-stage2-"))','any(|arg| arg.starts_with("--e28-stage2-") || arg.starts_with("--e28-stage3-"))')
    t += """
#[cfg(test)]
mod stage3_registration_tests {
    use super::*;
    #[test]
    fn fixed_stage3_cpu_and_wire_contract() {
        for id in stage3::ids() {
            let f=stage3::fixture(id).unwrap(); let p=f.prepare().unwrap();
            assert!(f.exact_input(&p));
            let cpu=execute(ExecuteRequest {backend:BackendId::CpuOracle,cpu_fallback:false,activations:f.activations(),batch:f.batch,prepared:&p},None).unwrap();
            assert_eq!(cpu.y,f.expected());assert!(!cpu.gpu_output_attached);
            let job=format!("JOB {STAGE3_FULL_SESSION} {id} {PCI} {} 1\\nGO\\n",f.y_hash);
            let mut out=Vec::new();serve(&mut io::Cursor::new(&job),&mut out,true,|_|Ok(Completed{output:cpu.y,launches:1,live_bytes:0,guard_checks:1})).unwrap();
            assert!(out.ends_with(b"GUARDS 1\\n"));
            assert!(String::from_utf8(out).unwrap().contains(&full_frame_bounded(f.expected(),STAGE3_MAX_VALUES).unwrap()));
            assert!(Job::parse(format!("JOB {STAGE2_FULL_SESSION} {id} {PCI} {} 1\\n",f.y_hash).as_bytes()).is_err());
        }
        assert!(full_frame_bounded(&vec![0;STAGE3_MAX_VALUES+1],STAGE3_MAX_VALUES).is_err());
        assert!(full_frame(&[0;1281]).is_err());
    }
}
"""
    p.write_text(t)
    p=s/"worker_ipc.rs";t=p.read_text()
    t=replace(t,"mod stage2;","mod stage2;\n#[path = \"stage3_expected.rs\"]\nmod stage3;\nconst STAGE3_FULL_SESSION: &str = \"e28-gold-stage3-model-held-v1\";\nconst STAGE3_MAX_VALUES: usize = 27648;\nconst STAGE3_FULL_LIMIT: usize = 16 * STAGE3_MAX_VALUES + 1024;")
    t=replace(t,"    Stage2Full,","    Stage2Full,\n    Stage3Full,")
    t=replace(t,"    fn full_output(&self) -> bool {","    /// Exact Stage 3 model-shaped output, admitted independently.\n    #[must_use]\n    pub fn new_stage3_fixture(command: Command, start_deadline: Instant) -> Self { let mut worker=Self::new_managed_fixture(command,start_deadline);worker.mode=Mode::Stage3Full;worker }\n    fn full_output(&self) -> bool {")
    t=replace(t,"matches!(self.mode, Mode::ManagedGuardedFull | Mode::Stage2Full)","matches!(self.mode, Mode::ManagedGuardedFull | Mode::Stage2Full | Mode::Stage3Full)")
    t=t.replace("                | Mode::Stage2Full\n","                | Mode::Stage2Full\n                | Mode::Stage3Full\n")
    t=replace(t,"            Mode::Stage2Inline | Mode::Stage2Full => {","            Mode::Stage3Full => { if binding.session_id != STAGE3_FULL_SESSION || binding.pci != \"00000000:01:00.0\" || binding.launches != 1 { return None; } let (digest,values)=stage3_case(&binding.fixture_id)?; (binding.output_sha256==digest).then(||values.to_vec()) }\n            Mode::Stage2Inline | Mode::Stage2Full => {")
    t=replace(t,"            FULL_LIMIT\n        } else {","            if self.mode == Mode::Stage3Full { STAGE3_FULL_LIMIT } else { FULL_LIMIT }\n        } else {")
    t=replace(t,"let Some(frame) = full_frame(&values) else {","let Some(frame) = full_frame(&values, if self.mode == Mode::Stage3Full { STAGE3_MAX_VALUES } else { FULL_MAX_VALUES }) else {")
    t=replace(t,"decode_full(frame)","decode_full(frame, if self.mode == Mode::Stage3Full { STAGE3_MAX_VALUES } else { FULL_MAX_VALUES })")
    t=replace(t,"fn full_frame(values: &[i64]) -> Option<String> {\n    if !(17..=FULL_MAX_VALUES).contains(&values.len()) {","/// Exact Stage 3 expected output for the separate fixed cohort.\n#[must_use]\npub fn stage3_case(id: &str) -> Option<([u8;32], &'static [i64])> { stage3::CASES.iter().find(|(name,_,_)| *name==id).map(|(_,digest,values)|(*digest,*values)) }\nfn full_frame(values: &[i64], max: usize) -> Option<String> {\n    if !(17..=max).contains(&values.len()) {")
    t=replace(t,"fn decode_full(frame: &[u8]) -> Option<Vec<i64>> {","fn decode_full(frame: &[u8], max:usize) -> Option<Vec<i64>> {")
    t=replace(t,"if !(17..=FULL_MAX_VALUES).contains(&count)","if !(17..=max).contains(&count)")
    t += """
#[cfg(test)]
mod stage3_registration_tests {
    use super::*;
    #[test]
    fn stage3_large_output_bound_and_exact_bindings() {
        for (id,digest,values) in &stage3::CASES {
            let mut binding=crate::Policy::e28_host().binding;
            binding.fixture_id=(*id).to_owned();binding.session_id=STAGE3_FULL_SESSION.to_owned();binding.output_sha256=*digest;binding.launches=1;
            let worker=IpcWorker::new_stage3_fixture(Command::new("/bin/false"),Instant::now());
            assert_eq!(worker.expected_values(&binding).as_deref(),Some(*values));
            let frame=full_frame(values,STAGE3_MAX_VALUES).unwrap();
            assert!(frame.len()<STAGE3_FULL_LIMIT);
            assert_eq!(decode_full(frame.as_bytes(),STAGE3_MAX_VALUES).as_deref(),Some(*values));
            assert!(decode_full(&frame.as_bytes()[..frame.len()-1],STAGE3_MAX_VALUES).is_none());
            binding.output_sha256=[0;32];assert!(worker.expected_values(&binding).is_none());
            binding.output_sha256=*digest;binding.session_id=STAGE2_FULL_SESSION.to_owned();assert!(worker.expected_values(&binding).is_none());
        }
        assert!(full_frame(&vec![0;STAGE3_MAX_VALUES+1],STAGE3_MAX_VALUES).is_none());
        assert!(full_frame(&[0;1281],FULL_MAX_VALUES).is_none());
    }
}
"""
    p.write_text(t)
    p=s/"native_collector.rs";t=p.read_text()
    t=replace(t,'let full = session == "e28-gold-stage2-full-held-v1";\n        assert!(full || session == "e28-gold-stage2-inline-held-v1");','let stage3 = session == "e28-gold-stage3-model-held-v1";\n        let full = stage3 || session == "e28-gold-stage2-full-held-v1";\n        assert!(full || session == "e28-gold-stage2-inline-held-v1");')
    t=replace(t,"let (digest, expected) = crate::worker_ipc::stage2_case(&fixture, full).unwrap();","let (digest, expected) = if stage3 { crate::worker_ipc::stage3_case(&fixture) } else { crate::worker_ipc::stage2_case(&fixture, full) }.unwrap();")
    t=replace(t,"let mut worker = crate::worker_ipc::IpcWorker::new_stage2_fixture(command, deadline, full);","let mut worker = if stage3 { crate::worker_ipc::IpcWorker::new_stage3_fixture(command, deadline) } else { crate::worker_ipc::IpcWorker::new_stage2_fixture(command, deadline, full) };")
    # Keep actual numerical bytes in protected receipt rather than huge debug log.
    start=t.index("E28_GPU_STAGE2 status="); t=t[:start]+replace(t[start:],"report.worker_reaped,worker.verified_values(),worker.reaped_exit_code(),clock.now_ms());","report.worker_reaped,worker.verified_values().map(<[i64]>::len),worker.reaped_exit_code(),clock.now_ms());")
    # Native stage2/3 always uses guarded=true: remove only unreachable branches.
    start=t.index("fn owner_native_stage2_capsule()")
    end=t.index("fn native_stage2_coordinator_role()",start)
    seg=t[start:end]
    seg=replace(seg,"        let guarded = true;\n","")
    seg=replace(seg,'        let initial = if guarded {\n            Some(\n                preanchor(&mut journal, Instant::now() + Duration::from_millis(180))\n                    .expect("pre-warmup journal anchor"),\n            )\n        } else {\n            None\n        };','        let (boot, chain, captured) = preanchor(&mut journal, Instant::now() + Duration::from_millis(180)).expect("pre-warmup journal anchor");')
    seg=replace(seg,'        let source = if guarded {\n            PersistentSource::with_initial_sample(journal, sensor)\n        } else {\n            PersistentSource::new(journal, sensor)\n        };','        let source = PersistentSource::with_initial_sample(journal, sensor);')
    seg=replace(seg,'        if let Some((boot, chain, captured)) = initial {\n            assert!(\n                captured.elapsed() <= Duration::from_secs(5),\n                "pre-warmup anchor expired"\n            );\n            collector.boot = Some(boot);\n            collector.chain = Some(chain);\n        }','        assert!(captured.elapsed() <= Duration::from_secs(5), "pre-warmup anchor expired");\n        collector.boot = Some(boot);\n        collector.chain = Some(chain);')
    t=t[:start]+seg+t[end:]
    p.write_text(t)
    print("STAGE3_FIXED_CANDIDATE_GENERATED_NO_GPU")
if __name__=="__main__":main()
