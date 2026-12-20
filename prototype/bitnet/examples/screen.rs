//! Exploratory comparison of the actual admitted wrapper implementations.
use computing_prototype::profile_quintrit;
use computing_runner::{Backend, ExecutedBackend, Executor, Request};
use std::fs::{self, File};
use std::hint::black_box;
use std::path::Path;
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

fn main() {
    let args: Vec<_> = std::env::args().collect();
    assert_eq!(args.len(), 7, "worker B M K input output");
    let worker = Path::new(&args[1]);
    let batch: usize = args[2].parse().unwrap();
    let rows: usize = args[3].parse().unwrap();
    let cols: usize = args[4].parse().unwrap();
    let bytes = fs::read(&args[5]).unwrap();
    assert_eq!(bytes.len(), (batch + rows) * cols);
    let values: Vec<_> = bytes.into_iter().map(|v| i8::from_ne_bytes([v])).collect();
    let (activations, weights) = values.split_at(batch * cols);
    let req = Request {
        activations,
        weights,
        batch,
        rows,
        cols,
    };
    let executor = Executor::new(worker).unwrap();
    let oracle = executor.execute(Backend::Oracle, req).unwrap();
    fs::write(
        &args[6],
        oracle
            .values
            .iter()
            .flat_map(|v| v.to_le_bytes())
            .collect::<Vec<_>>(),
    )
    .unwrap();
    let backends = [
        (Backend::Oracle, ExecutedBackend::Oracle, "oracle"),
        (
            Backend::Quintrit,
            ExecutedBackend::QuintritWideAvx2,
            "quintrit",
        ),
        (Backend::BitNet, ExecutedBackend::BitNetAvx2, "bitnet"),
    ];
    for &(id, actual, _) in &backends {
        let r = executor.execute(id, req).unwrap();
        assert_eq!(r.backend, actual);
        assert_eq!(r.values, oracle.values);
    }
    // Warm each backend for both a call count and time floor.
    let call = |i: usize| {
        let (backend, actual, _) = backends[i];
        let r = executor.execute(backend, black_box(req)).unwrap();
        assert_eq!(r.backend, actual);
        // Retain every output until comparison; do not time equality scanning.
        black_box(r.values)
    };
    for (i, &(_, _, name)) in backends.iter().enumerate() {
        let start = Instant::now();
        let mut count = 0;
        while count < 5 || start.elapsed() < Duration::from_millis(200) {
            assert_eq!(call(i), oracle.values);
            count += 1;
        }
        println!(
            "warm {name} {count} {}",
            start.elapsed().as_secs_f64() * 1000.0
        );
    }
    // ABC/CBA is ABBA for each pair. 32 calls per backend.
    for block in 0..16 {
        for i in [0, 1, 2, 2, 1, 0] {
            let start = Instant::now();
            let result = call(i);
            let ms = start.elapsed().as_secs_f64() * 1000.0;
            assert_eq!(result, oracle.values);
            println!("total {} {block} {ms}", backends[i].2);
        }
    }
    // Independent instrumented calls, same implementation and same input.
    // These phases do not include validation, allocation, or process transport.
    for block in 0..8 {
        for name in ["quintrit", "bitnet", "bitnet", "quintrit"] {
            if name == "quintrit" {
                let (result, p) = profile_quintrit(req).unwrap();
                assert_eq!(result, oracle.values);
                println!(
                    "phase {name} {block} {} {} {} {}",
                    p.pack.as_secs_f64() * 1000.,
                    p.prepare.as_secs_f64() * 1000.,
                    p.kernel.as_secs_f64() * 1000.,
                    p.epilogue.as_secs_f64() * 1000.
                );
            } else {
                let r = Command::new(worker)
                    .args(&args[2..5])
                    .arg("--profile")
                    .env_clear()
                    .stdin(Stdio::from(File::open(&args[5]).unwrap()))
                    .output()
                    .unwrap();
                assert!(r.status.success());
                assert_eq!(r.stdout, fs::read(&args[6]).unwrap());
                let line = std::str::from_utf8(&r.stderr).unwrap().trim();
                let phases = line.strip_prefix("phases_ms ").unwrap();
                assert_eq!(phases.split_whitespace().count(), 4);
                println!("phase {name} {block} {phases}");
            }
        }
    }
}
