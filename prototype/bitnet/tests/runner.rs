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

#[test]
fn bounded_session_preserves_each_frame_and_order() {
    use computing_runner::ActivationBatch;
    let executor = executor();
    for (rows, cols) in [(32, 128), (32, 2048), (32, 16384), (18, 4096)] {
        let weights: Vec<_> = [-1i8, 0, 1].into_iter().cycle().take(rows * cols).collect();
        let activations: Vec<_> = [(1, -128), (5, 127), (4, -1), (3, 0), (1, 123)]
            .into_iter()
            .map(|(b, v)| vec![v; b * cols])
            .collect();
        let frames: Vec<_> = activations
            .iter()
            .map(|x| ActivationBatch {
                activations: x,
                batch: x.len() / cols,
            })
            .collect();
        let reference: Vec<_> = frames
            .iter()
            .map(|f| {
                executor
                    .execute(
                        Backend::Oracle,
                        Request {
                            activations: f.activations,
                            weights: &weights,
                            batch: f.batch,
                            rows,
                            cols,
                        },
                    )
                    .unwrap()
                    .values
            })
            .collect();
        for backend in [Backend::BitNet, Backend::Quintrit] {
            if backend == Backend::Quintrit && rows % 32 != 0 {
                continue;
            }
            let p = executor.prepare(backend, &weights, rows, cols).unwrap();
            let expected: Vec<_> = frames
                .iter()
                .map(|f| p.execute(f.activations, f.batch).unwrap())
                .collect();
            let actual = p.execute_many(&frames).unwrap();
            assert_eq!(actual, expected);
            assert_eq!(
                actual.into_iter().map(|r| r.values).collect::<Vec<_>>(),
                reference
            );
            // Reusing the plan for a new finite group cannot retain prior outputs.
            assert_eq!(p.execute_many(&frames[1..3]).unwrap(), expected[1..3]);
        }
    }
}

#[test]
fn session_validates_every_frame_and_aggregate_before_execution() {
    use computing_runner::ActivationBatch;
    let executor = executor();
    let x = vec![1i8; 1024 * 64];
    let valid = ActivationBatch {
        activations: &x,
        batch: 64,
    };
    let invalid = ActivationBatch {
        activations: &x[..1],
        batch: 64,
    };
    let empty = ActivationBatch {
        activations: &[],
        batch: 0,
    };
    let w = vec![1; 1024 * 1024];
    for backend in [Backend::BitNet, Backend::Quintrit] {
        let p = executor.prepare(backend, &w, 1024, 1024).unwrap();
        assert!(matches!(
            p.execute_many(&[]),
            Err(Failure::UnsupportedBackend)
        ));
        assert!(matches!(
            p.execute_many(&[valid, invalid]),
            Err(Failure::Contract(_))
        ));
        assert!(matches!(
            p.execute_many(&[valid, empty]),
            Err(Failure::UnsupportedBackend)
        ));
        assert!(matches!(
            p.execute_many(&[valid; 3]),
            Err(Failure::ResourceLimit)
        )); // aggregate terms
        assert!(matches!(
            p.execute_many(&[valid; 65]),
            Err(Failure::ResourceLimit)
        ));
        let small = vec![1i8; 1024];
        let f = ActivationBatch {
            activations: &small,
            batch: 1,
        };
        assert_eq!(
            p.execute_many(&[f]).unwrap(),
            vec![p.execute(&small, 1).unwrap()]
        );
    }
}

#[test]
fn native_session_rejects_invalid_full_stream_before_output() {
    use std::io::Write;
    use std::process::{Command, Stdio};
    let path = std::env::var_os("COMPUTING_BITNET_WORKER").unwrap();
    let mut valid = Vec::new();
    valid.extend(1u32.to_le_bytes());
    valid.extend(2u32.to_le_bytes());
    valid.extend(vec![0u8; 3 * 128]);
    valid.extend(vec![0x55u8; 32]); // packed zero ternary weights
    let mut trailing = valid.clone();
    trailing.push(0);
    let mut reserved = valid.clone();
    *reserved.last_mut().unwrap() = 255;
    let mut zero = valid.clone();
    zero[..4].fill(0);
    let mut huge = valid.clone();
    huge[..4].copy_from_slice(&u32::MAX.to_le_bytes());
    for (count, mode, stream) in [
        ("2", "--session-v1", valid[..valid.len() - 1].to_vec()),
        ("2", "--session-v1", trailing),
        ("2", "--session-v1", reserved),
        ("2", "--session-v1", zero),
        ("2", "--session-v1", huge),
        ("65", "--session-v1", valid.clone()),
        ("2", "--session-v2", valid.clone()),
        ("2", "--session-v1", vec![1, 0, 0]), // incomplete header
    ] {
        let mut child = Command::new(&path)
            .args([count, "1", "128", mode])
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .unwrap();
        let _ = child.stdin.take().unwrap().write_all(&stream);
        let result = child.wait_with_output().unwrap();
        assert!(!result.status.success());
        assert_eq!(result.stdout, [] as [u8; 0]);
    }
}

#[test]
fn session_worker_failure_and_truncation_are_atomic() {
    use computing_runner::ActivationBatch;
    use std::os::unix::fs::{DirBuilderExt, PermissionsExt};
    struct Cleanup(std::path::PathBuf);
    impl Drop for Cleanup {
        fn drop(&mut self) {
            let _ = std::fs::remove_dir_all(&self.0);
        }
    }
    let dir = std::env::temp_dir().join(format!("computing-session-test-{}", std::process::id()));
    std::fs::DirBuilder::new().mode(0o700).create(&dir).unwrap();
    let cleanup = Cleanup(dir);
    let worker = cleanup.0.join("worker");
    let input = [0i8; 128];
    let frames = [ActivationBatch {
        activations: &input,
        batch: 1,
    }; 2];
    for (body, expected) in [
        ("head -c 16 /dev/zero", None),
        ("head -c 8 /dev/zero; exit 3", Some(Failure::BackendFailure)),
        ("head -c 8 /dev/zero", Some(Failure::InvalidBackendOutput)),
        ("head -c 17 /dev/zero", Some(Failure::InvalidBackendOutput)),
    ] {
        // This fixture refuses per-frame worker calls; only the explicit group
        // protocol can succeed. No trusted native code is replaced.
        std::fs::write(&worker,format!("#!/bin/sh\ncase \"$4\" in\n--pack-v1) head -c 32 /dev/zero;;\n--session-v1) [ \"$1\" = 2 ] || exit 4; {body};;\n*) exit 5;;\nesac\n")).unwrap();
        std::fs::set_permissions(&worker, std::fs::Permissions::from_mode(0o700)).unwrap();
        let executor = Executor::new(&worker).unwrap();
        let prepared = executor
            .prepare(Backend::BitNet, &[0; 128], 1, 128)
            .unwrap();
        match expected {
            None => assert_eq!(
                prepared
                    .execute_many(&frames)
                    .unwrap()
                    .iter()
                    .map(|r| r.values.clone())
                    .collect::<Vec<_>>(),
                vec![vec![0], vec![0]]
            ),
            Some(error) => assert_eq!(prepared.execute_many(&frames), Err(error)),
        }
    }
}

#[test]
fn model_projection_shapes_match_reference_on_raw_prepared_and_group_paths() {
    use computing_runner::ActivationBatch;
    let executor = executor();
    for (rows, cols) in [(6912, 2560), (2560, 6912), (2560, 2560)] {
        // All positive weights and extreme activations exercise accumulation
        // across many 1920-column native tiles (and the exact f32 conversion).
        let weights = vec![1i8; rows * cols];
        let negative = vec![-128i8; cols];
        let positive = vec![127i8; 2 * cols];
        let frames = [
            ActivationBatch {
                activations: &negative,
                batch: 1,
            },
            ActivationBatch {
                activations: &positive,
                batch: 2,
            },
        ];
        let oracle: Vec<_> = frames
            .iter()
            .map(|f| {
                executor
                    .execute(
                        Backend::Oracle,
                        Request {
                            activations: f.activations,
                            weights: &weights,
                            batch: f.batch,
                            rows,
                            cols,
                        },
                    )
                    .unwrap()
                    .values
            })
            .collect();
        assert_eq!(oracle[0], vec![-128 * i64::try_from(cols).unwrap(); rows]);
        assert_eq!(
            oracle[1],
            vec![127 * i64::try_from(cols).unwrap(); 2 * rows]
        );
        for backend in [Backend::Quintrit, Backend::BitNet] {
            let prepared = executor.prepare(backend, &weights, rows, cols).unwrap();
            let expected: Vec<_> = frames
                .iter()
                .map(|f| {
                    executor
                        .execute(
                            backend,
                            Request {
                                activations: f.activations,
                                weights: &weights,
                                batch: f.batch,
                                rows,
                                cols,
                            },
                        )
                        .unwrap()
                })
                .collect();
            for (i, result) in expected.iter().enumerate() {
                assert_eq!(result.values, oracle[i]);
                assert_eq!(
                    prepared
                        .execute(frames[i].activations, frames[i].batch)
                        .unwrap(),
                    *result
                );
            }
            assert_eq!(prepared.execute_many(&frames).unwrap(), expected);
        }
    }
}

#[test]
fn native_projection_budget_rejects_weight_or_aggregate_overflow() {
    use std::io::Write;
    use std::process::{Command, Stdio};
    let path = std::env::var_os("COMPUTING_BITNET_WORKER").unwrap();
    for (args, input) in [
        (["1", "4609", "4096", "--pack-v1"], vec![]),
        (["8", "6912", "2560", "--prepared-v1"], vec![]),
        (
            ["2", "6912", "2560", "--session-v1"],
            [4u32.to_le_bytes(), 4u32.to_le_bytes()].concat(),
        ),
        (["32769", "1", "128", "--prepared-v1"], vec![]),
        (["32769", "128", "128", "--prepared-v1"], vec![]),
    ] {
        let mut child = Command::new(&path)
            .args(args)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .unwrap();
        let _ = child.stdin.take().unwrap().write_all(&input);
        let r = child.wait_with_output().unwrap();
        assert_eq!(r.status.code(), Some(2)); // admission, not short input
        assert_eq!(r.stdout, [] as [u8; 0]);
    }
}
