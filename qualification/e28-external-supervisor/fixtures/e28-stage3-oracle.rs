//! Independent C expected bytes vs Rust CPU backend and E04 generator.
use computing_oracle::backend::{execute, prepare_pentary, prepare_ternary, BackendId, ExecuteRequest};
use computing_oracle::{Pentary, Ternary};
use std::path::Path;

fn sample(seed: &mut u64) -> u8 {
    *seed ^= *seed << 13;
    *seed ^= *seed >> 7;
    *seed ^= *seed << 17;
    seed.to_le_bytes()[0]
}
fn read(path: &Path, size: usize) -> Vec<u8> {
    assert_eq!(usize::try_from(path.metadata().unwrap().len()).unwrap(), size);
    let result = std::fs::read(path).unwrap();
    assert_eq!(result.len(), size);
    result
}
#[test]
fn stage3_exact_cpu() {
    let dir = std::path::PathBuf::from(std::env::var_os("E28_STAGE3_REFERENCE_DIR").unwrap());
    let mut count = 0;
    for (m,k) in [(1024,1024),(2560,2560),(6912,2560),(2560,6912)] {
        for (kind,base,group) in [("ternary",3_u8,5_usize),("pentary",5,3)] {
            let tag = format!("s3-{kind}-{m}x{k}");
            let w = read(&dir.join(format!("{tag}.w.i8")), m*k);
            let x = read(&dir.join(format!("{tag}.x.i8")), 4*k);
            let y = read(&dir.join(format!("{tag}.y.i64le")), 4*m*8);
            let packed = read(&dir.join(format!("{tag}.packed.u8")),m*k.div_ceil(group));
            let mut seed=20_261_220_u64;
            assert!(w.iter().all(|v| *v== (i8::try_from(sample(&mut seed)%base).unwrap()-i8::try_from(base/2).unwrap()).to_ne_bytes()[0]));
            assert!(x.iter().all(|v| *v==sample(&mut seed)));
            let w: Vec<i8> = w.into_iter().map(|v|i8::from_ne_bytes([v])).collect();
            let x: Vec<i8> = x.into_iter().map(|v|i8::from_ne_bytes([v])).collect();
            let prepared = if base==3 {
                let weights:Vec<_>=w.iter().map(|v|Ternary::try_from(*v).unwrap()).collect();
                prepare_ternary(&weights,m,k).unwrap()
            } else {
                let weights:Vec<_>=w.iter().map(|v|Pentary::try_from(*v).unwrap()).collect();
                prepare_pentary(&weights,m,k).unwrap()
            };
            assert_eq!(prepared.payload(),packed, "{tag} packed");
            for b in [1,4] {
                let result=execute(ExecuteRequest { backend:BackendId::CpuOracle,cpu_fallback:false,activations:&x[..b*k],batch:b,prepared:&prepared },None).unwrap();
                assert_eq!(result.backend_id,BackendId::CpuOracle);
                assert!(!result.gpu_output_attached);
                let actual:Vec<_>=result.y.iter().flat_map(|v|v.to_le_bytes()).collect();
                assert_eq!(actual,&y[..b*m*8],"{tag} B={b}");
                count+=1;
            }
        }
    }
    assert_eq!(count,16);
}
