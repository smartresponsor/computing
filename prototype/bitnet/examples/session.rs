//! Exploratory finite-group amortization; frame dispatch is unchanged.
use computing_runner::{ActivationBatch, Backend, Executor, Request, ResultMatrix};
use std::{
    hint::black_box,
    path::Path,
    time::{Duration, Instant},
};

fn sample(next: &mut u64) -> u8 {
    *next ^= *next << 13;
    *next ^= *next >> 7;
    *next ^= *next << 17;
    next.to_le_bytes()[0]
}

fn main() {
    let worker = std::env::args().nth(1).expect("absolute worker path");
    let executor = Executor::new(Path::new(&worker)).unwrap();
    for (batch, rows, cols, count) in [
        (1, 1024, 1024, 16),
        (4, 1024, 1024, 16),
        (16, 1024, 2048, 4),
        (64, 1024, 1024, 2),
    ] {
        let mut seed = 20_261_220u64;
        let weights: Vec<_> = (0..rows * cols)
            .map(|_| i8::try_from(sample(&mut seed) % 3).unwrap() - 1)
            .collect();
        let inputs: Vec<Vec<i8>> = (0..count)
            .map(|_| {
                (0..batch * cols)
                    .map(|_| i8::from_ne_bytes([sample(&mut seed)]))
                    .collect()
            })
            .collect();
        let frames: Vec<_> = inputs
            .iter()
            .map(|x| ActivationBatch {
                activations: x,
                batch,
            })
            .collect();
        let expected: Vec<_> = frames
            .iter()
            .map(|f| {
                executor
                    .execute(
                        Backend::Oracle,
                        Request {
                            activations: f.activations,
                            weights: &weights,
                            batch,
                            rows,
                            cols,
                        },
                    )
                    .unwrap()
                    .values
            })
            .collect();
        let bitnet = executor
            .prepare(Backend::BitNet, &weights, rows, cols)
            .unwrap();
        let quintrit = executor
            .prepare(Backend::Quintrit, &weights, rows, cols)
            .unwrap();
        let perform = |kind| -> Vec<ResultMatrix> {
            match kind {
                0 => frames
                    .iter()
                    .map(|f| bitnet.execute(f.activations, f.batch).unwrap())
                    .collect(),
                1 => bitnet.execute_many(black_box(&frames)).unwrap(),
                2 => quintrit.execute_many(black_box(&frames)).unwrap(),
                _ => unreachable!(),
            }
        };
        let verify = |actual: Vec<ResultMatrix>, kind| {
            assert_eq!(actual.len(), expected.len());
            let backend = if kind == 2 {
                computing_runner::ExecutedBackend::QuintritWideAvx2
            } else {
                computing_runner::ExecutedBackend::BitNetAvx2
            };
            for (r, want) in actual.iter().zip(&expected) {
                assert_eq!(r.backend, backend);
                assert_eq!(&r.values, want);
            }
        };
        let names = ["bitnet-separate", "bitnet-session", "quintrit-group"];
        for (kind, name) in names.iter().enumerate() {
            verify(perform(kind), kind);
            let start = Instant::now();
            let mut calls = 0;
            while calls < 5 || start.elapsed() < Duration::from_millis(200) {
                verify(perform(kind), kind);
                calls += 1;
            }
            println!(
                "warm,{batch},{rows},{cols},{count},{name},{calls},{:.9}",
                start.elapsed().as_secs_f64() * 1000.
            );
        }
        for block in 0..8 {
            for kind in [0, 1, 2, 2, 1, 0] {
                let start = Instant::now();
                let output = perform(kind);
                let ms = start.elapsed().as_secs_f64() * 1000.;
                verify(output, kind);
                println!(
                    "sample,{batch},{rows},{cols},{count},{},{block},{ms:.9}",
                    names[kind]
                );
            }
        }
    }
}
