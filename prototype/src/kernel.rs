//! Safe wrapper around the admitted upstream full-range wide kernel.
use crate::contract::{Failure, Request};
use quintrit_core::lut::{build_activation_lut_wide, gemv_lut_wide_1xn, transform_weights_lut};
use quintrit_core::pack::pack_matrix;
use std::time::{Duration, Instant};

/// Instrumented numerical phases (validation and process transport excluded).
#[derive(Debug, Default)]
pub struct PhaseTimes {
    /// Weight packing and tiling.
    pub pack: Duration,
    /// Activation LUT preparation.
    pub prepare: Duration,
    /// Numerical kernel.
    pub kernel: Duration,
    /// Checked output conversion.
    pub epilogue: Duration,
}
pub(crate) fn wide(request: Request<'_>) -> Result<Vec<i64>, Failure> {
    wide_impl(request, false).map(|(values, _)| values)
}
pub(crate) fn wide_impl(
    request: Request<'_>,
    profile: bool,
) -> Result<(Vec<i64>, PhaseTimes), Failure> {
    // The executor validated input extents and weights; the planner verified the
    // CPU, tile size, exact-f32 bound and resource limits before entering here.
    std::panic::catch_unwind(|| {
        let mut phases = PhaseTimes::default();
        let start = profile.then(Instant::now);
        let packed = pack_matrix(request.weights, request.rows, request.cols);
        let tiled = transform_weights_lut(&packed, request.rows, request.cols);
        if let Some(t) = start {
            phases.pack += t.elapsed();
        }
        let mut values = Vec::new();
        values
            .try_reserve_exact(request.batch * request.rows)
            .map_err(|_| Failure::ResourceLimit)?;
        let mut row = vec![0.0_f32; request.rows];
        // cols is bounded by 131072 and fits i32 by construction.
        let bound = 128 * i32::try_from(request.cols).map_err(|_| Failure::ResourceLimit)?;
        for x in request.activations.chunks_exact(request.cols) {
            let start = profile.then(Instant::now);
            let lut = build_activation_lut_wide(x, request.cols);
            // NaN sentinel detects unwritten output (including on repeated rows).
            row.fill(f32::NAN);
            if let Some(t) = start {
                phases.prepare += t.elapsed();
            }
            let start = profile.then(Instant::now);
            gemv_lut_wide_1xn(&tiled, &lut, request.rows, request.cols, &mut row);
            if let Some(t) = start {
                phases.kernel += t.elapsed();
            }
            let start = profile.then(Instant::now);
            for &v in &row {
                values.push(checked_transport(v, bound)?);
            }
            if let Some(t) = start {
                phases.epilogue += t.elapsed();
            }
        }
        Ok((values, phases))
    })
    .map_err(|_| Failure::BackendFailure)?
}

// bound <= 2^24 is exact in f32, and the finite integral range is proven
// before widening; the cast cannot truncate or wrap.
#[allow(clippy::cast_precision_loss, clippy::cast_possible_truncation)]
fn checked_transport(v: f32, bound: i32) -> Result<i64, Failure> {
    if !v.is_finite() || v.fract() != 0.0 || v.abs() > bound as f32 {
        return Err(Failure::InvalidBackendOutput);
    }
    Ok(v as i64)
}
