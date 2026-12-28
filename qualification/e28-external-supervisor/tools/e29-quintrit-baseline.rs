//! E29 exact CPU-only Quintrit AVX2 prepared-weight timing.
use computing_prototype::{ExecutedBackend, PreparedQuintrit};
use std::{env, fs, path::Path, time::Instant};

fn main() {
    let args: Vec<String> = env::args().collect();
    assert_eq!(args.len(), 7);
    let dir = Path::new(&args[1]);
    assert_eq!(args[2], "ternary");
    let batch: usize = args[3].parse().unwrap();
    let rows: usize = args[4].parse().unwrap();
    let cols: usize = args[5].parse().unwrap();
    let repeats: usize = args[6].parse().unwrap();
    assert!(matches!(batch, 1 | 4) && (1..=10).contains(&repeats));
    assert!(matches!(
        (rows, cols),
        (1024, 1024) | (2560 | 6912, 2560) | (2560, 6912)
    ));
    let tag = format!("s3-ternary-{rows}x{cols}");
    let read = |suffix: &str| fs::read(dir.join(format!("{tag}.{suffix}"))).unwrap();
    let signed = |suffix| {
        read(suffix)
            .into_iter()
            .map(|byte| i8::from_ne_bytes([byte]))
            .collect::<Vec<_>>()
    };
    let weights = signed("w.i8");
    let activations = signed("x.i8");
    let expected = read("y.i64le");
    assert_eq!(weights.len(), rows * cols);
    assert_eq!(activations.len(), 4 * cols);
    assert_eq!(expected.len(), 4 * rows * 8);
    let y: Vec<i64> = expected[..batch * rows * 8]
        .as_chunks::<8>()
        .0
        .iter()
        .map(|c| i64::from_le_bytes(*c))
        .collect();
    for repeat in 0..repeats {
        let start = Instant::now();
        let prepared = PreparedQuintrit::new(&weights, rows, cols).unwrap();
        let prep = start.elapsed().as_nanos();
        let packed = prepared.packed_bytes();
        for mode in ["cold", "warm"] {
            let start = Instant::now();
            let out = prepared
                .execute(&activations[..batch * cols], batch)
                .unwrap();
            let elapsed = start.elapsed().as_nanos();
            assert_eq!(out.backend, ExecutedBackend::QuintritWideAvx2);
            assert_eq!(out.values, y, "numerical mismatch");
            println!("{repeat},{mode},{prep},{elapsed},{packed}");
        }
    }
}
