//! Execute the existing qualified CPU prototype on a captured real-model operator.
use computing_prototype::{ExecutedBackend, PreparedQuintrit};
use std::{env, fs, path::Path, time::Instant};
#[allow(clippy::many_single_char_names)] // Matrix notation in a bounded research example.
fn main() {
    const B: usize = 6;
    const M: usize = 6912;
    const K: usize = 2560;
    let args: Vec<_> = env::args().collect();
    assert_eq!(args.len(), 2);
    let d = Path::new(&args[1]);
    let read_i8 = |name: &str| {
        fs::read(d.join(name))
            .unwrap()
            .into_iter()
            .map(|v| i8::from_ne_bytes([v]))
            .collect::<Vec<_>>()
    };
    let w = read_i8("weights.i8");
    let x = read_i8("activations.i8");
    assert_eq!(w.len(), M * K);
    assert_eq!(x.len(), B * K);
    let raw = fs::read(d.join("oracle.i64le")).unwrap();
    assert_eq!(raw.len(), B * M * 8);
    let expected: Vec<i64> = raw
        .as_chunks::<8>()
        .0
        .iter()
        .map(|v| i64::from_le_bytes(*v))
        .collect();
    let now = Instant::now();
    let p = PreparedQuintrit::new(&w, M, K).unwrap();
    let prep = now.elapsed().as_nanos();
    println!("PREPARE_NS={prep} PACKED_BYTES={}", p.packed_bytes());
    for i in 0..5 {
        let now = Instant::now();
        let v = p.execute(&x, B).unwrap();
        let ns = now.elapsed().as_nanos();
        assert_eq!(v.backend, ExecutedBackend::QuintritWideAvx2);
        assert_eq!(v.values, expected);
        println!(
            "REAL_OPERATOR_QUINTRIT_PASS repeat={i} batch={B} elements={} execute_ns={ns}",
            v.values.len()
        );
        if i == 0 {
            let bytes: Vec<u8> = v.values.iter().flat_map(|v| v.to_le_bytes()).collect();
            fs::write(d.join("quintrit.i64le"), bytes).unwrap();
        }
    }
}
