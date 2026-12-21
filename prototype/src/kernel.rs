//! Safe wrapper around the admitted upstream full-range wide kernel.
use crate::contract::{Backend, ExecutedBackend, Failure, Request, ResultMatrix};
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
/// Immutable, process-local Quintrit wide representation. No format import/export.
pub struct PreparedQuintrit {
    tiled: Vec<u8>,
    rows: usize,
    cols: usize,
}

impl PreparedQuintrit {
    /// Validate and pack once for repeated independent activation matrices.
    /// # Errors
    /// Returns typed input, resource or backend failures.
    pub fn new(weights: &[i8], rows: usize, cols: usize) -> Result<Self, Failure> {
        crate::validate_weights(weights, rows, cols)?;
        crate::planner::select(
            Backend::Quintrit,
            Request {
                weights,
                rows,
                cols,
                batch: 1,
                activations: &[],
            },
        )?;
        pack(weights, rows, cols)
    }

    /// Execute without revisiting or repacking logical weights.
    /// # Errors
    /// Rejects invalid dimensions, unsupported batch or backend failures.
    pub fn execute(&self, activations: &[i8], batch: usize) -> Result<ResultMatrix, Failure> {
        crate::validate_activations(activations, batch, self.rows, self.cols)?;
        if batch == 0 {
            return Err(Failure::UnsupportedBackend);
        }
        let (values, _) = self.multiply(activations, batch, false)?;
        Ok(ResultMatrix {
            values,
            backend: ExecutedBackend::QuintritWideAvx2,
        })
    }

    /// Size of the retained transformed weight bytes, excluding allocator overhead.
    #[must_use]
    pub fn packed_bytes(&self) -> usize {
        self.tiled.len()
    }

    fn multiply(
        &self,
        activations: &[i8],
        batch: usize,
        profile: bool,
    ) -> Result<(Vec<i64>, PhaseTimes), Failure> {
        std::panic::catch_unwind(|| {
            let mut phases = PhaseTimes::default();
            let mut values = Vec::new();
            values
                .try_reserve_exact(batch * self.rows)
                .map_err(|_| Failure::ResourceLimit)?;
            let mut row = vec![0.0_f32; self.rows];
            let bound = 128 * i32::try_from(self.cols).map_err(|_| Failure::ResourceLimit)?;
            for x in activations.chunks_exact(self.cols) {
                let start = profile.then(Instant::now);
                let lut = build_activation_lut_wide(x, self.cols);
                row.fill(f32::NAN);
                if let Some(t) = start {
                    phases.prepare += t.elapsed();
                }
                let start = profile.then(Instant::now);
                gemv_lut_wide_1xn(&self.tiled, &lut, self.rows, self.cols, &mut row);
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
}

fn pack(weights: &[i8], rows: usize, cols: usize) -> Result<PreparedQuintrit, Failure> {
    std::panic::catch_unwind(|| {
        let packed = pack_matrix(weights, rows, cols);
        let tiled = transform_weights_lut(&packed, rows, cols);
        PreparedQuintrit { tiled, rows, cols }
    })
    .map_err(|_| Failure::BackendFailure)
}

pub(crate) fn wide_impl(
    request: Request<'_>,
    profile: bool,
) -> Result<(Vec<i64>, PhaseTimes), Failure> {
    let start = profile.then(Instant::now);
    let prepared = pack(request.weights, request.rows, request.cols)?;
    let pack_time = start.map_or(Duration::ZERO, |t| t.elapsed());
    let (values, mut phases) = prepared.multiply(request.activations, request.batch, profile)?;
    phases.pack = pack_time;
    Ok((values, phases))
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
