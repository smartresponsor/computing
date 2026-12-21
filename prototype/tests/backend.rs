//! End-to-end backend selection and exactness regression tests.
use computing_prototype::{execute, profile_quintrit, Backend, ExecutedBackend, Failure, Request};

#[test]
fn wide_matches_oracle_on_full_range_and_tails() {
    let (batch, rows, cols) = (3, 32, 161);
    let activations: Vec<i8> = [-128, 127, -1, 0, 1]
        .into_iter()
        .cycle()
        .take(batch * cols)
        .collect();
    let weights: Vec<i8> = [-1, 0, 1].into_iter().cycle().take(rows * cols).collect();
    let request = Request {
        activations: &activations,
        weights: &weights,
        batch,
        rows,
        cols,
    };
    let reference = execute(Backend::Oracle, request).unwrap();
    let auto = execute(Backend::Auto, request).unwrap();
    assert_eq!(auto.values, reference.values);
    #[cfg(target_arch = "x86_64")]
    if std::is_x86_feature_detected!("avx2") {
        assert_eq!(auto.backend, ExecutedBackend::QuintritWideAvx2);
        assert_eq!(execute(Backend::Quintrit, request).unwrap(), auto);
        assert_eq!(profile_quintrit(request).unwrap().0, reference.values);
    }
}

#[test]
fn fallback_is_explicit_and_required_backend_rejects_shape() {
    let request = Request {
        activations: &[-128, 127],
        weights: &[-1, 1],
        batch: 1,
        rows: 1,
        cols: 2,
    };
    let result = execute(Backend::Auto, request).unwrap();
    assert_eq!(result.backend, ExecutedBackend::Oracle);
    assert_eq!(result.values, [255]);
    assert_eq!(
        execute(Backend::Quintrit, request),
        Err(Failure::UnsupportedBackend)
    );
    assert!(matches!(
        profile_quintrit(request),
        Err(Failure::UnsupportedBackend)
    ));
}

#[test]
fn empty_and_invalid_shapes_and_values() {
    let request = Request {
        activations: &[],
        weights: &[],
        batch: 2,
        rows: 3,
        cols: 0,
    };
    assert_eq!(execute(Backend::Auto, request).unwrap().values, [0; 6]);
    let invalid = Request {
        activations: &[1],
        weights: &[2],
        batch: 1,
        rows: 1,
        cols: 1,
    };
    assert!(matches!(
        execute(Backend::Auto, invalid),
        Err(Failure::Contract(_))
    ));
    assert!(matches!(
        execute(
            Backend::Auto,
            Request {
                weights: &[],
                ..invalid
            }
        ),
        Err(Failure::Contract(_))
    ));
    assert_eq!(
        execute(
            Backend::Auto,
            Request {
                batch: usize::MAX,
                ..request
            }
        ),
        Err(Failure::ResourceLimit)
    );
}

#[test]
fn wide_extremes_reproduce_qualification() {
    for (batch, rows, cols) in [(1, 32, 5), (2, 64, 640), (4, 64, 999), (16, 32, 128)] {
        for value in [-128, 127] {
            let acts = vec![value; batch * cols];
            let weights = vec![1; rows * cols];
            let request = Request {
                activations: &acts,
                weights: &weights,
                batch,
                rows,
                cols,
            };
            let result = execute(Backend::Auto, request).unwrap();
            assert_eq!(
                result.values,
                vec![i64::from(value) * i64::try_from(cols).unwrap(); batch * rows]
            );
            assert_eq!(
                result.values,
                execute(Backend::Oracle, request).unwrap().values
            );
        }
    }
}

#[test]
fn prepared_quintrit_is_exact_across_independent_calls() {
    use computing_prototype::PreparedQuintrit;
    #[cfg(target_arch = "x86_64")]
    if !std::is_x86_feature_detected!("avx2") {
        return;
    }
    let (rows, cols) = (32, 161);
    let mut weights: Vec<i8> = [-1, 0, 1].into_iter().cycle().take(rows * cols).collect();
    let expected_weights = weights.clone();
    let prepared = PreparedQuintrit::new(&weights, rows, cols).unwrap();
    weights.fill(0);
    assert!(prepared.packed_bytes() > 0);
    for batch in [1, 3, 16] {
        let x: Vec<_> = [-128i8, 127, 0, 1, -1]
            .into_iter()
            .cycle()
            .take(batch * cols)
            .collect();
        let reference = execute(
            Backend::Oracle,
            Request {
                activations: &x,
                weights: &expected_weights,
                batch,
                rows,
                cols,
            },
        )
        .unwrap();
        assert_eq!(
            prepared.execute(&x, batch).unwrap().values,
            reference.values
        );
    }
    assert!(matches!(
        prepared.execute(&[], 1),
        Err(Failure::Contract(_))
    ));
    assert!(matches!(
        prepared.execute(&[], 0),
        Err(Failure::UnsupportedBackend)
    ));
    assert!(matches!(
        prepared.execute(&[], usize::MAX),
        Err(Failure::ResourceLimit)
    ));
    assert!(matches!(
        PreparedQuintrit::new(&[2; 32], 32, 1),
        Err(Failure::Contract(_))
    ));
}

#[test]
fn projection_weight_budget_changes_without_loosening_other_limits() {
    use computing_prototype::validate_dimensions;
    for (rows, cols) in [(6912, 2560), (2560, 6912), (2560, 2560), (4608, 4096)] {
        assert!(validate_dimensions(1, rows, cols).is_ok());
    }
    assert_eq!(
        validate_dimensions(1, 4609, 4096),
        Err(Failure::ResourceLimit)
    );
    assert_eq!(
        validate_dimensions(32_769, 1, 128),
        Err(Failure::ResourceLimit)
    );
    assert_eq!(
        validate_dimensions(32_769, 128, 1),
        Err(Failure::ResourceLimit)
    );
    assert!(validate_dimensions(8, 4096, 4096).is_ok());
    assert_eq!(
        validate_dimensions(9, 4096, 4096),
        Err(Failure::ResourceLimit)
    );
    assert_eq!(
        validate_dimensions(8, 6912, 2560),
        Err(Failure::ResourceLimit)
    );
    assert_eq!(
        validate_dimensions(1, usize::MAX, usize::MAX),
        Err(Failure::ResourceLimit)
    );
}
