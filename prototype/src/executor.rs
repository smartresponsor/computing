//! Validate inputs, choose a backend and execute through one consumer entry point.

use crate::contract::{Backend, ExecutedBackend, Failure, Request, ResultMatrix};
use crate::{kernel, planner};
use computing_oracle::{gemm_ternary, Activations, Ternary, TernaryWeights};

/// Validate the shared consumer input without invoking a numerical backend.
///
/// # Errors
/// Returns typed input or resource errors.
pub fn validate_request(request: Request<'_>) -> Result<(), Failure> {
    validated_weights(request).map(|_| ())
}

/// Validate dimensions alone against shared prototype resource limits.
/// # Errors
/// Returns `ResourceLimit` before allocation for out-of-bound dimensions or products.
pub fn validate_dimensions(batch: usize, rows: usize, cols: usize) -> Result<(), Failure> {
    planner::bound(Request {
        activations: &[],
        weights: &[],
        batch,
        rows,
        cols,
    })
}

/// Validate output and activation extents against the shared prototype resource limits.
/// # Errors
/// Returns a typed shape or resource failure before computation.
pub fn validate_activations(
    activations: &[i8],
    batch: usize,
    rows: usize,
    cols: usize,
) -> Result<(), Failure> {
    validate_dimensions(batch, rows, cols)?;
    Activations::new(activations, batch, cols)?;
    Ok(())
}

/// Validate a weight matrix once, before backend-specific preparation.
/// # Errors
/// Returns the shared shape, weight or resource error.
pub fn validate_weights(weights: &[i8], rows: usize, cols: usize) -> Result<(), Failure> {
    validate_request(Request {
        weights,
        rows,
        cols,
        batch: 0,
        activations: &[],
    })
}

fn validated_weights(request: Request<'_>) -> Result<Vec<Ternary>, Failure> {
    validate_activations(
        request.activations,
        request.batch,
        request.rows,
        request.cols,
    )?;

    let expected = request.rows * request.cols;
    if request.weights.len() != expected {
        return Err(computing_oracle::Error::LengthMismatch {
            what: "ternary weights",
            expected,
            actual: request.weights.len(),
        }
        .into());
    }
    let mut validated = Vec::new();
    validated
        .try_reserve_exact(expected)
        .map_err(|_| Failure::ResourceLimit)?;
    for &weight in request.weights {
        validated.push(Ternary::try_from(weight)?);
    }
    Ok(validated)
}

/// Execute an exact unit-scale ternary operation under prototype limits.
///
/// # Errors
/// Returns typed input, resource, backend selection or backend execution failures.
pub fn execute(backend: Backend, request: Request<'_>) -> Result<ResultMatrix, Failure> {
    let validated = validated_weights(request)?;
    let acts = Activations::new(request.activations, request.batch, request.cols)?;
    let weights = TernaryWeights::new(&validated, request.rows, request.cols)?;
    let selected = planner::select(backend, request)?;
    let values = match selected {
        ExecutedBackend::Oracle => gemm_ternary(&acts, &weights)?,
        ExecutedBackend::QuintritWideAvx2 => kernel::wide(request)?,
        ExecutedBackend::BitNetAvx2 => return Err(Failure::UnsupportedBackend),
    };
    Ok(ResultMatrix {
        values,
        backend: selected,
    })
}

/// Measure the admitted Quintrit implementation, excluding validation from phases.
/// # Errors
/// Returns the same typed failures as explicitly selecting Quintrit.
pub fn profile_quintrit(request: Request<'_>) -> Result<(Vec<i64>, crate::PhaseTimes), Failure> {
    validate_request(request)?;
    planner::select(Backend::Quintrit, request)?;
    kernel::wide_impl(request, true)
}
