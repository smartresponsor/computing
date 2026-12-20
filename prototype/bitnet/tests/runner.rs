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

#[test]
fn prepared_weights_reused_with_exact_extremes_and_tiles() {
    let executor = executor();
    for (rows, cols) in [(32, 128), (32, 2048), (32, 16384), (18, 4096)] {
        let mut weights = vec![1i8; rows * cols];
        let reference_weights = weights.clone();
        let bitnet = executor
            .prepare(Backend::BitNet, &weights, rows, cols)
            .unwrap();
        let quintrit = if rows % 32 == 0 {
            Some(
                executor
                    .prepare(Backend::Quintrit, &weights, rows, cols)
                    .unwrap(),
            )
        } else {
            None
        };
        weights.fill(-1);
        assert_eq!(bitnet.packed_bytes(), rows * cols / 4);
        for (batch, fill) in [(1, -128), (5, 127), (4, -1), (3, 0)] {
            let x = vec![fill; batch * cols];
            let oracle = executor
                .execute(
                    Backend::Oracle,
                    Request {
                        activations: &x,
                        weights: &reference_weights,
                        batch,
                        rows,
                        cols,
                    },
                )
                .unwrap();
            let actual = bitnet.execute(&x, batch).unwrap();
            assert_eq!(actual.backend, ExecutedBackend::BitNetAvx2);
            assert_eq!(actual.values, oracle.values);
            if let Some(q) = &quintrit {
                assert_eq!(q.execute(&x, batch).unwrap().values, oracle.values);
            }
        }
        assert!(matches!(bitnet.execute(&[], 1), Err(Failure::Contract(_))));
        assert!(matches!(
            bitnet.execute(&[], 0),
            Err(Failure::UnsupportedBackend)
        ));
        assert!(matches!(
            bitnet.execute(&[], usize::MAX),
            Err(Failure::ResourceLimit)
        ));
    }
}

#[test]
fn prepared_weight_pattern_parity_and_refusals() {
    let executor = executor();
    let (rows, cols, batch) = (64, 2048, 5);
    let w: Vec<_> = [-1i8, 0, 1].into_iter().cycle().take(rows * cols).collect();
    let x: Vec<_> = [-128i8, 127, 0, -1, 1]
        .into_iter()
        .cycle()
        .take(batch * cols)
        .collect();
    let reference = executor
        .execute(
            Backend::Oracle,
            Request {
                activations: &x,
                weights: &w,
                batch,
                rows,
                cols,
            },
        )
        .unwrap();
    for backend in [Backend::Quintrit, Backend::BitNet] {
        let p = executor.prepare(backend, &w, rows, cols).unwrap();
        assert_eq!(p.execute(&x, batch).unwrap().values, reference.values);
        assert!(matches!(
            executor.prepare(backend, &[2; 4096], 32, 128),
            Err(Failure::Contract(_))
        ));
        assert!(matches!(
            executor.prepare(backend, &[], usize::MAX, 128),
            Err(Failure::ResourceLimit)
        ));
    }
    assert!(matches!(
        executor.prepare(Backend::Auto, &w, rows, cols),
        Err(Failure::UnsupportedBackend)
    ));
    assert!(matches!(
        executor.prepare(Backend::BitNet, &[1; 127], 1, 127),
        Err(Failure::UnsupportedBackend)
    ));
    let failed = Executor::new(std::path::Path::new("/bin/true")).unwrap();
    assert!(matches!(
        failed.prepare(Backend::BitNet, &[1; 128], 1, 128),
        Err(Failure::InvalidBackendOutput)
    ));
}

#[test]
fn native_prepared_protocol_rejects_malformed_bytes() {
    use std::io::Write;
    use std::process::{Command, Stdio};
    let path = std::env::var_os("COMPUTING_BITNET_WORKER").unwrap();
    for (mode, bytes) in [
        ("--prepared-v1", vec![0u8; 159]),   // short
        ("--prepared-v1", vec![0u8; 161]),   // trailing byte
        ("--prepared-v1", vec![255u8; 160]), // reserved lanes
        ("--pack-v1", vec![2u8; 128]),       // invalid weight
        ("--prepared-v2", vec![0u8; 160]),   // unknown version
    ] {
        let mut child = Command::new(&path)
            .args(["1", "1", "128", mode])
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .unwrap();
        let _ = child.stdin.take().unwrap().write_all(&bytes);
        let result = child.wait_with_output().unwrap();
        assert!(!result.status.success());
        assert_eq!(result.stdout, [] as [u8; 0]);
    }
}
