//! End-to-end tests require the explicitly built and pinned native worker.
use computing_runner::{Backend, ExecutedBackend, Executor, Failure, Request};
use std::path::PathBuf;

fn executor() -> Executor {
    let path = PathBuf::from(
        std::env::var_os("COMPUTING_BITNET_WORKER")
            .expect("build the native worker and set COMPUTING_BITNET_WORKER"),
    );
    Executor::new(&path).unwrap()
}

#[test]
fn all_backends_share_the_exact_contract() {
    let executor = executor();
    for (batch, rows, cols) in [
        (1, 1, 128),
        (3, 20, 640),
        (4, 18, 640),
        (5, 32, 128),
        (16, 64, 1024),
        (1, 32, 1_920),
        (1, 32, 2_048),
        (5, 18, 4_096),
        (1, 32, 16_384),
    ] {
        for (x_pattern, w_pattern) in [
            ([-128, 127, 0, -1, 1], [-1, 0, 1]),
            ([-128; 5], [1; 3]),
            ([127; 5], [1; 3]),
            ([127; 5], [0; 3]),
        ] {
            let x: Vec<i8> = x_pattern.into_iter().cycle().take(batch * cols).collect();
            let w: Vec<i8> = w_pattern.into_iter().cycle().take(rows * cols).collect();
            let req = Request {
                activations: &x,
                weights: &w,
                batch,
                rows,
                cols,
            };
            let oracle = executor.execute(Backend::Oracle, req).unwrap();
            let actual = executor.execute(Backend::BitNet, req).unwrap();
            assert_eq!(actual.backend, ExecutedBackend::BitNetAvx2);
            assert_eq!(actual.values, oracle.values);
            if rows % 32 == 0 {
                let q = executor.execute(Backend::Quintrit, req).unwrap();
                assert_eq!(q.values, oracle.values);
            }
        }
    }
}

#[test]
fn rejects_bad_shape_invalid_weight_and_unavailable_backend() {
    let executor = executor();
    let req = Request {
        activations: &[1],
        weights: &[1],
        batch: 1,
        rows: 1,
        cols: 1,
    };
    assert_eq!(
        executor.execute(Backend::BitNet, req),
        Err(Failure::UnsupportedBackend)
    );
    assert!(matches!(
        executor.execute(
            Backend::BitNet,
            Request {
                weights: &[2],
                ..req
            }
        ),
        Err(Failure::Contract(_))
    ));
    assert_eq!(executor.execute(Backend::Auto, req).unwrap().values, [1]);
    assert!(matches!(
        Executor::new(std::path::Path::new("relative-worker")),
        Err(Failure::UnsupportedBackend)
    ));
}

#[test]
fn process_failures_do_not_return_fallback_or_partial_output() {
    let x = [1; 128];
    let w = [1; 128];
    let req = Request {
        activations: &x,
        weights: &w,
        batch: 1,
        rows: 1,
        cols: 128,
    };
    let empty = Executor::new(std::path::Path::new("/bin/true")).unwrap();
    assert_eq!(
        empty.execute(Backend::BitNet, req),
        Err(Failure::InvalidBackendOutput)
    );
    let bad = Executor::new(std::path::Path::new("/bin/false")).unwrap();
    assert_eq!(
        bad.execute(Backend::BitNet, req),
        Err(Failure::BackendFailure)
    );
}
