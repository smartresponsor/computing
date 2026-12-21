//! Synthetic model-shaped projection screen, not model inference or physical lab evidence.
use computing_runner::{ActivationBatch, Backend, Executor, Request};
use std::{
    hint::black_box,
    io::Write,
    path::Path,
    process::{Command, Stdio},
    time::{Duration, Instant},
};

fn sample(next: &mut u64) -> u8 {
    *next ^= *next << 13;
    *next ^= *next >> 7;
    *next ^= *next << 17;
    next.to_le_bytes()[0]
}

fn digest(bytes: &[u8]) -> String {
    let mut child = Command::new("sha256sum")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    child.stdin.take().unwrap().write_all(bytes).unwrap();
    let output = child.wait_with_output().unwrap();
    assert!(output.status.success());
    String::from_utf8(output.stdout)
        .unwrap()
        .split_whitespace()
        .next()
        .unwrap()
        .to_owned()
}

fn record_hashes(rows: usize, cols: usize, weights: &[i8], x: &[i8], oracle: &[i64]) {
    let weight_bytes: Vec<_> = weights.iter().map(|v| v.to_ne_bytes()[0]).collect();
    let activation_bytes: Vec<_> = x.iter().map(|v| v.to_ne_bytes()[0]).collect();
    let result_bytes: Vec<_> = oracle.iter().flat_map(|v| v.to_le_bytes()).collect();
    println!(
        "hash,{rows},{cols},{},{},{}",
        digest(&weight_bytes),
        digest(&activation_bytes),
        digest(&result_bytes)
    );
}

fn main() {
    let worker = std::env::args().nth(1).expect("absolute native worker");
    let executor = Executor::new(Path::new(&worker)).unwrap();
    for (rows, cols) in [(1024, 1024), (6912, 2560), (2560, 6912), (2560, 2560)] {
        let mut seed = 20_261_220u64;
        let weights: Vec<_> = (0..rows * cols)
            .map(|_| i8::try_from(sample(&mut seed) % 3).unwrap() - 1)
            .collect();
        let x: Vec<_> = (0..4 * cols)
            .map(|_| i8::from_ne_bytes([sample(&mut seed)]))
            .collect();
        let frames: Vec<_> = x
            .chunks_exact(cols)
            .map(|a| ActivationBatch {
                activations: a,
                batch: 1,
            })
            .collect();
        let oracle = executor
            .execute(
                Backend::Oracle,
                Request {
                    activations: &x,
                    weights: &weights,
                    batch: 4,
                    rows,
                    cols,
                },
            )
            .unwrap();
        record_hashes(rows, cols, &weights, &x, &oracle.values);
        let backends = [(Backend::Quintrit, "quintrit"), (Backend::BitNet, "bitnet")];
        let mut plans = Vec::new();
        for (backend, name) in backends {
            for attempt in 0..5 {
                let start = Instant::now();
                let plan = executor.prepare(backend, &weights, rows, cols).unwrap();
                let elapsed = start.elapsed().as_secs_f64() * 1000.;
                assert_eq!(plan.execute(&x, 4).unwrap().values, oracle.values);
                println!(
                    "prepare,{rows},{cols},{name},{attempt},{},{elapsed:.9}",
                    plan.packed_bytes()
                );
                if attempt == 4 {
                    plans.push(plan);
                }
            }
        }
        // The three scenarios differ in semantics, not just in timing:
        // B1 warm API, B4 true batch, four independent B1 requests.
        for scenario in ["single", "batch4", "group4"] {
            let perform = |i: usize| -> Vec<i64> {
                let p = &plans[i];
                match scenario {
                    "single" => p.execute(black_box(&x[..cols]), 1).unwrap().values,
                    "batch4" => p.execute(black_box(&x), 4).unwrap().values,
                    "group4" => p
                        .execute_many(black_box(&frames))
                        .unwrap()
                        .into_iter()
                        .flat_map(|r| r.values)
                        .collect(),
                    _ => unreachable!(),
                }
            };
            let expected = if scenario == "single" {
                &oracle.values[..rows]
            } else {
                &oracle.values[..]
            };
            for (i, (_, name)) in backends.iter().enumerate() {
                assert_eq!(perform(i), expected);
                let start = Instant::now();
                let mut count = 0;
                while count < 5 || start.elapsed() < Duration::from_millis(200) {
                    assert_eq!(perform(i), expected);
                    count += 1;
                }
                println!(
                    "warm,{rows},{cols},{scenario},{name},{count},{:.9}",
                    start.elapsed().as_secs_f64() * 1000.
                );
            }
            for block in 0..8 {
                for i in [0, 1, 1, 0] {
                    let start = Instant::now();
                    let result = perform(i);
                    let ms = start.elapsed().as_secs_f64() * 1000.;
                    assert_eq!(result, expected);
                    println!(
                        "sample,{rows},{cols},{scenario},{},{block},{ms:.9}",
                        backends[i].1
                    );
                }
            }
        }
    }
}
