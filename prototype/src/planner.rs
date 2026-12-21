//! Admission and selection; accelerated paths must be executable and exact.

use crate::contract::{Backend, ExecutedBackend, Failure, Request};

const MAX_F32_EXACT_COLS: usize = 131_072;
const MAX_DIMENSION: usize = 131_072;
// Keep activation/output and arithmetic limits unchanged; admit the
// 17,694,720-weight BitNet 2B feed-forward projections.
const MAX_ELEMENTS: usize = 4_194_304;
const MAX_WEIGHT_ELEMENTS: usize = 18 * 1_048_576;
const MAX_TERMS: usize = 134_217_728;

pub(crate) fn bound(request: Request<'_>) -> Result<(), Failure> {
    let (b, m, k) = (request.batch, request.rows, request.cols);
    if [b, m, k].iter().any(|&dim| dim > MAX_DIMENSION) {
        return Err(Failure::ResourceLimit);
    }
    if m.checked_mul(k).is_none_or(|n| n > MAX_WEIGHT_ELEMENTS) {
        return Err(Failure::ResourceLimit);
    }
    for (a, z) in [(b, k), (b, m)] {
        if a.checked_mul(z).is_none_or(|n| n > MAX_ELEMENTS) {
            return Err(Failure::ResourceLimit);
        }
    }
    if b.checked_mul(m)
        .and_then(|n| n.checked_mul(k))
        .is_none_or(|n| n > MAX_TERMS)
    {
        return Err(Failure::ResourceLimit);
    }
    Ok(())
}

pub(crate) fn select(requested: Backend, request: Request<'_>) -> Result<ExecutedBackend, Failure> {
    #[cfg(target_arch = "x86_64")]
    let supported = std::is_x86_feature_detected!("avx2");
    #[cfg(not(target_arch = "x86_64"))]
    let supported = false;
    let eligible = supported
        && request.batch > 0
        && request.rows > 0
        && request.rows.is_multiple_of(32)
        && request.cols > 0
        && request.cols <= MAX_F32_EXACT_COLS;

    match requested {
        Backend::Oracle => Ok(ExecutedBackend::Oracle),
        Backend::Auto if !eligible => Ok(ExecutedBackend::Oracle),
        Backend::Auto | Backend::Quintrit if eligible => Ok(ExecutedBackend::QuintritWideAvx2),
        _ => Err(Failure::UnsupportedBackend),
    }
}
