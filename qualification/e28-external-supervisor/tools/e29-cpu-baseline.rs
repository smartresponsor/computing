//! CPU-only timing harness using the exact E28 packed backend API.
//! No device initialization, external dependencies or implicit fallback.
use computing_oracle::backend::{
    execute, prepare_pentary_bytes, prepare_ternary_bytes, BackendId, ExecuteRequest,
};
use std::{env, fs, path::Path, time::Instant};

fn run() {
    let args: Vec<String> = env::args().collect();
    assert_eq!(args.len(), 7);
    let (dir, kind) = (Path::new(&args[1]), args[2].as_str());
    let batch: usize = args[3].parse().unwrap();
    let rows: usize = args[4].parse().unwrap();
    let cols: usize = args[5].parse().unwrap();
    let repeats: usize = args[6].parse().unwrap();
    assert!(matches!(kind, "ternary" | "pentary"));
    assert!(matches!(batch, 1 | 4) && (1..=10).contains(&repeats));
    assert!(matches!(
        (rows, cols),
        (1024, 1024) | (2560 | 6912, 2560) | (2560, 6912)
    ));
    let tag = format!("s3-{kind}-{rows}x{cols}");
    let read = |suffix: &str| fs::read(dir.join(format!("{tag}.{suffix}"))).unwrap();
    let packed = read("packed.u8");
    let x: Vec<i8> = read("x.i8")[..batch * cols]
        .iter()
        .map(|x| i8::from_ne_bytes([*x]))
        .collect();
    let expected = read("y.i64le");
    let y: Vec<i64> = expected[..batch * rows * 8]
        .as_chunks::<8>()
        .0
        .iter()
        .map(|c| i64::from_le_bytes(*c))
        .collect();
    for repeat in 0..repeats {
        let prepare_start = Instant::now();
        let prepared = match kind {
            "ternary" => prepare_ternary_bytes(&packed, rows, cols),
            "pentary" => prepare_pentary_bytes(&packed, rows, cols),
            _ => unreachable!(),
        }
        .unwrap();
        let prep = prepare_start.elapsed().as_nanos();
        for mode in ["cold", "warm"] {
            let start = Instant::now();
            let out = execute(
                ExecuteRequest {
                    backend: BackendId::CpuOracle,
                    cpu_fallback: false,
                    activations: &x,
                    batch,
                    prepared: &prepared,
                },
                None,
            )
            .unwrap();
            let elapsed = start.elapsed().as_nanos();
            assert_eq!(out.backend_id, BackendId::CpuOracle);
            assert!(!out.gpu_output_attached);
            assert_eq!(out.y, y, "numerical mismatch");
            println!("{repeat},{mode},{prep},{elapsed}");
        }
    }
}
fn main() {
    run();
}
