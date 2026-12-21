//! Exploratory preparation-amortization comparison, not a lab benchmark.
use computing_runner::{Backend, Executor, Request};
use std::{hint::black_box, path::Path, time::Instant};

fn sample(next: &mut u64) -> u8 {
    *next ^= *next << 13;
    *next ^= *next >> 7;
    *next ^= *next << 17;
    next.to_le_bytes()[0]
}

fn main() {
    let worker = std::env::args()
        .nth(1)
        .expect("absolute native worker path");
    let executor = Executor::new(Path::new(&worker)).unwrap();
    for (batch, rows, cols) in [(1, 1024, 1024), (16, 1024, 2048), (64, 1024, 1024)] {
        let mut seed = 20_261_220;
        let weights: Vec<i8> = (0..rows * cols)
            .map(|_| i8::try_from(sample(&mut seed) % 3).unwrap() - 1)
            .collect();
        let inputs: Vec<Vec<i8>> = (0..4)
            .map(|_| {
                (0..batch * cols)
                    .map(|_| i8::from_ne_bytes([sample(&mut seed)]))
                    .collect()
            })
            .collect();
        let request = |x| Request {
            activations: x,
            weights: &weights,
            batch,
            rows,
            cols,
        };
        let expected: Vec<_> = inputs
            .iter()
            .map(|x| {
                executor
                    .execute(Backend::Oracle, request(x))
                    .unwrap()
                    .values
            })
            .collect();
        for (backend, name) in [(Backend::Quintrit, "quintrit"), (Backend::BitNet, "bitnet")] {
            let check = executor.prepare(backend, &weights, rows, cols).unwrap();
            for (index, x) in inputs.iter().enumerate() {
                let before = executor.execute(backend, request(x)).unwrap();
                let after = check.execute(x, batch).unwrap();
                assert_eq!(before.values, expected[index]);
                assert_eq!(after, before);
            }
            // Warm both surfaces before collecting any sample.
            for _ in 0..2 {
                assert_eq!(
                    executor
                        .execute(backend, request(&inputs[0]))
                        .unwrap()
                        .values,
                    expected[0]
                );
                assert_eq!(
                    check.execute(&inputs[0], batch).unwrap().values,
                    expected[0]
                );
            }
            drop(check);
            for block in 0..4 {
                let start = Instant::now();
                let prepared = executor.prepare(backend, &weights, rows, cols).unwrap();
                println!(
                    "prep,{batch},{rows},{cols},{name},{block},{},{:.9}",
                    prepared.packed_bytes(),
                    start.elapsed().as_secs_f64() * 1000.
                );
                for repeat in 0..16 {
                    let index = repeat % inputs.len();
                    // ABBA over successive requests within each plan.
                    for reuse in if repeat % 2 == 0 {
                        [false, true]
                    } else {
                        [true, false]
                    } {
                        let start = Instant::now();
                        let output = if reuse {
                            prepared.execute(black_box(&inputs[index]), batch).unwrap()
                        } else {
                            executor
                                .execute(backend, black_box(request(&inputs[index])))
                                .unwrap()
                        };
                        let ms = start.elapsed().as_secs_f64() * 1000.;
                        assert_eq!(output.values, expected[index]);
                        println!(
                            "{},{batch},{rows},{cols},{name},{block},{repeat},{ms:.9}",
                            if reuse { "reuse" } else { "raw" }
                        );
                    }
                }
            }
        }
    }
}
