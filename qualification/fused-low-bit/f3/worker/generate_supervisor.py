#!/usr/bin/env python3
"""Transform a disposable copy of the prior M5/E29 supervisor; keep F3 held."""
import hashlib,json,struct,sys
from pathlib import Path
def rep(s,a,b):
    if s.count(a)!=1:raise ValueError("SOURCE_DRIFT "+a[:80])
    return s.replace(a,b)
def main():
    tree,root=map(Path,sys.argv[1:])
    manifest=json.loads((root/"manifest.json").read_bytes())
    if hashlib.sha256((root/"manifest.json").read_bytes()).hexdigest()!="77780e9228d2789bef2ae84bc701a630af0114d59d2a397c0823a790534b0b5b":raise ValueError("SOURCE_PIN")
    rs=["//! Fixed F3 independent expected results. Local-only tensor bytes.","use super::InlineCase;"]
    names={}
    for c in manifest["cases"]:
        key=c["payloads"]["expected"]["sha256"]
        if key in names:continue
        raw=(root/c["id"]/"expected.bin").read_bytes()
        if hashlib.sha256(raw).hexdigest()!=key or len(raw)!=8*c["output_count"]:raise ValueError("OUTPUT_PIN")
        values=struct.unpack("<"+"q"*c["output_count"],raw);name=f"V{len(names)}";names[key]=name
        rs.append(f"static {name}:[i64;{len(values)}]=["+",".join(format(v,"_d") for v in values)+"];")
    rs.append("pub(super) static CASES:[InlineCase;16]=[")
    for c in manifest["cases"]:
        key=c["payloads"]["expected"]["sha256"]
        rs.append(f'("{c["id"]}",[{",".join(str(x) for x in bytes.fromhex(key))}],&{names[key]}),')
    rs.append("];")
    (tree/"src/f3_expected.rs").write_text("\n".join(rs)+"\n")
    p=tree/"src/worker_ipc.rs";s=p.read_text()
    s=rep(s,"const E29_PAIR_LIMIT: usize = 2 * STAGE3_FULL_LIMIT;",'''const E29_PAIR_LIMIT: usize = 2 * STAGE3_FULL_LIMIT;
#[path = "f3_expected.rs"] mod f3;
const F3_PAIR_SESSION:&str="f3-gold-pair-held-v1";
const F3_MAX_VALUES:usize=6144;
const F3_PAIR_LIMIT:usize=2*(16*F3_MAX_VALUES+1024);''')
    s=rep(s,"    E29Pair,","    E29Pair,\n    F3Pair,")
    a="    fn full_output(&self) -> bool {"
    s=rep(s,a,'''    /// Separate fixed F3 paired mode, no live authorization.
    #[must_use]
    pub fn new_f3_pair(command:Command,start_deadline:Instant)->Self{
        let mut worker=Self::new_managed_fixture(command,start_deadline);
        worker.mode=Mode::F3Pair;
        worker
    }
    fn paired(&self)->bool{matches!(self.mode,Mode::E29Pair|Mode::F3Pair)}
'''+a)
    s=s.replace("| Mode::E29Pair\n","| Mode::E29Pair | Mode::F3Pair\n")
    a="        if matches!(self.mode, Mode::Stage3Full | Mode::E29Pair) {"
    s=rep(s,a,"        if self.mode==Mode::F3Pair {F3_MAX_VALUES} else if matches!(self.mode, Mode::Stage3Full | Mode::E29Pair) {")
    a="            Mode::E29Pair => {"
    s=rep(s,a,'''            Mode::F3Pair=>{
                if binding.session_id!=F3_PAIR_SESSION||binding.pci!="00000000:01:00.0"||binding.launches!=2{return None;}
                let (digest,values)=f3_case(&binding.fixture_id)?;
                (binding.output_sha256==digest).then(||values.to_vec())
            }
'''+a)
    a="            if self.mode == Mode::E29Pair {\n                E29_PAIR_LIMIT"
    s=rep(s,a,"            if self.mode==Mode::F3Pair {F3_PAIR_LIMIT} else if self.mode == Mode::E29Pair {\n                E29_PAIR_LIMIT")
    s=s.replace("if self.mode == Mode::E29Pair {","if self.paired() {")
    # first cap's F3-specific branch precedes paired E29 fallback
    s=rep(s,"decode_pair_frames(frame)\n","decode_pair_frames_with_max(frame,self.full_max_values())\n")
    a="fn decode_pair_frames(frame: &[u8]) -> Option<Vec<i64>> {"
    s=rep(s,a,'''#[cfg(test)]
fn decode_pair_frames(frame:&[u8])->Option<Vec<i64>>{decode_pair_frames_with_max(frame,STAGE3_MAX_VALUES)}
fn decode_pair_frames_with_max(frame: &[u8],max:usize) -> Option<Vec<i64>> {''')
    s=rep(s,"decode_full(&frame[..end], STAGE3_MAX_VALUES)?","decode_full(&frame[..end],max)?")
    s=rep(s,"decode_full(&frame[end..], STAGE3_MAX_VALUES)?","decode_full(&frame[end..],max)?")
    a="fn full_frame(values: &[i64], max: usize) -> Option<String> {"
    s=rep(s,a,'''/// Exact F3 registered output, never selected by the legacy E29 mode.
#[must_use]
pub fn f3_case(id:&str)->Option<([u8;32],&'static [i64])>{
    f3::CASES.iter().find(|(name,_,_)|*name==id).map(|(_,digest,values)|(*digest,*values))
}
'''+a)
    s+='''
#[cfg(test)]
mod f3_pair_tests{
    use super::*;
    #[test] fn f3_exact_registry_and_cross_session_refusals(){
        for (id,digest,values) in &f3::CASES{
            let mut b=crate::Policy::e28_host().binding;b.session_id=F3_PAIR_SESSION.to_owned();b.fixture_id=(*id).to_owned();b.output_sha256=*digest;b.launches=2;
            let w=IpcWorker::new_f3_pair(Command::new("/bin/false"),Instant::now());
            let old=IpcWorker::new_e29_pair(Command::new("/bin/false"),Instant::now());
            assert_eq!(w.expected_values(&b).as_deref(),Some(*values));assert!(old.expected_values(&b).is_none());
            let a=full_frame(values,F3_MAX_VALUES).unwrap();let both=format!("{a}{a}");
            assert!(both.len()<F3_PAIR_LIMIT);
            let actual=decode_pair_frames_with_max(both.as_bytes(),F3_MAX_VALUES).unwrap();
            assert_eq!(&actual[..values.len()],*values);assert_eq!(&actual[values.len()..],*values);
            assert!(decode_pair_frames_with_max(a.as_bytes(),F3_MAX_VALUES).is_none());
            assert!(decode_pair_frames_with_max(format!("{both}{a}").as_bytes(),F3_MAX_VALUES).is_none());
            let mut bad=values.to_vec();bad[0]^=1;let bad=full_frame(&bad,F3_MAX_VALUES).unwrap();
            assert!(decode_pair_frames_with_max(format!("{a}{bad}").as_bytes(),F3_MAX_VALUES).is_none());
            b.session_id=E29_PAIR_SESSION.to_owned();assert!(w.expected_values(&b).is_none());
            b.session_id=F3_PAIR_SESSION.to_owned();b.launches=1;assert!(w.expected_values(&b).is_none());
            b.launches=2;b.output_sha256[0]^=1;assert!(w.expected_values(&b).is_none());
        }
        assert!(full_frame(&vec![0;6145],F3_MAX_VALUES).is_none());
    }
}
'''
    p.write_text(s)
    p=tree/"tests/worker_ipc.rs";s=p.read_text()
    start=s.index("#[test]\nfn e29_maximum_pair_relay_and_negative_cases()")
    block=s[start:].replace("e29_maximum_pair_relay_and_negative_cases","f3_maximum_pair_relay_and_negative_cases").replace("s3-pentary-6912x2560-b4","f3-1536x576-b4-blocks8").replace("::stage3_case(","::f3_case(").replace("27648","6144").replace("e29-supervisor-wire-mock.py","f3-supervisor-wire-mock.py").replace("e29-gold-pair-held-v1","f3-gold-pair-held-v1").replace("::new_e29_pair(","::new_f3_pair(")
    p.write_text(s+"\n"+block)
    p=tree/"tests/fixtures/e29-supervisor-wire-mock.py"
    mock=p.read_text().replace("e29-gold-pair-held-v1 s3-pentary-6912x2560-b4","f3-gold-pair-held-v1 f3-1536x576-b4-blocks8").replace('Path(os.environ["E28_STAGE3_REFERENCE_DIR"])/"s3-pentary-6912x2560.y.i64le"','Path(os.environ["F3_REFERENCE_DIR"])/"f3-1536x576-b4-blocks8"/"expected.bin"').replace("221184","49152").replace("27648","6144")
    (p.parent/"f3-supervisor-wire-mock.py").write_text(mock)
    p=tree/"Cargo.toml";s=p.read_text();p.write_text(rep(s,'e29-native-pair = ["e28-native-stage2"]','e29-native-pair = ["e28-native-stage2"]\nf3-native-pair = ["e28-native-stage2"]'))
    p=tree/"src/native_collector.rs";s=p.read_text()
    start=s.index('    #[cfg(target_os = "linux")]\n    #[test]\n    #[ignore = "held E29 coordinator-only')
    end=s.index('    #[cfg(target_os = "linux")]\n    fn native_stage2_coordinator_role()',start)
    block=s[start:end].replace("held E29 coordinator-only","held F3 coordinator-only").replace("owner_native_e29_capsule","owner_native_f3_capsule").replace('const STAGE2_NATIVE_ENTRY_ENABLED: bool = cfg!(feature = "e29-native-pair");','const STAGE2_NATIVE_ENTRY_ENABLED: bool = cfg!(feature = "f3-native-pair");').replace("E29_NATIVE_ENTRY_HELD_NO_GPU","F3_NATIVE_ENTRY_HELD_NO_GPU").replace("E29_COORDINATOR_ROLE_REQUIRED_NO_GPU","F3_COORDINATOR_ROLE_REQUIRED_NO_GPU").replace("e29-gold-pair-held-v1","f3-gold-pair-held-v1").replace("::stage3_case(","::f3_case(").replace("::new_e29_pair(","::new_f3_pair(").replace("E29_GPU_PAIR","F3_GPU_PAIR")
    s=s[:end]+block+s[end:];p.write_text(s)
if __name__=="__main__":main()
