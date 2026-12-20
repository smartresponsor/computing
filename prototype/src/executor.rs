//! Validate inputs, choose a backend and execute through one consumer entry point.

use crate::contract::{Backend, ExecutedBackend, Failure, Request, ResultMatrix};
use crate::{kernel, planner};
use computing_oracle::{gemm_ternary, Activations, Ternary, TernaryWeights};

/// Execute an exact unit-scale ternary operation under prototype limits.
///
/// # Errors
/// Returns typed input, resource, backend selection or backend execution failures.
pub fn execute(backend: Backend, request: Request<'_>) -> Result<ResultMatrix, Failure> {
    planner::bound(request)?;
    let acts = Activations::new(request.activations, request.batch, request.cols)?;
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
    let weights = TernaryWeights::new(&validated, request.rows, request.cols)?;
    let selected = planner::select(backend, request)?;
    let values = match selected {
        ExecutedBackend::Oracle => gemm_ternary(&acts, &weights)?,
        ExecutedBackend::QuintritWideAvx2 => kernel::wide(request)?,
    };
    Ok(ResultMatrix {
        values,
        backend: selected,
    })
}
