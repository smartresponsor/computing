//! Consumer-visible types for the experimental integration boundary.

/// Requested execution strategy.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Backend {
    /// Select the admitted accelerated path when supported, otherwise the scalar oracle.
    Auto,
    /// Always use the independent exact scalar implementation.
    Oracle,
    /// Require the admitted Quintrit wide AVX2 path; never fall back silently.
    Quintrit,
    /// Require the isolated `BitNet` native runner (only available in the outer executor).
    BitNet,
}

/// Actual backend used.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ExecutedBackend {
    /// Exact scalar reference.
    Oracle,
    /// Quintrit wide AVX2 GEMV repeated per activation row.
    QuintritWideAvx2,
    /// `BitNet` `I2_S` AVX2 kernel via the isolated runner.
    BitNetAvx2,
}

/// Dense row-major unit-scale ternary multiplication, Y[B,M] = X[B,K] * W[M,K]^T.
#[derive(Debug, Clone, Copy)]
pub struct Request<'a> {
    /// X, B*K full-range signed INT8 activations.
    pub activations: &'a [i8],
    /// W, M*K weights from {-1,0,1}; validated on execution.
    pub weights: &'a [i8],
    /// Number of activation rows (B).
    pub batch: usize,
    /// Number of weight rows (M).
    pub rows: usize,
    /// Inner dimension (K).
    pub cols: usize,
}

/// Successful exact integer result. No partial output is returned on failure.
#[derive(Debug, PartialEq, Eq)]
pub struct ResultMatrix {
    /// Row-major B*M exact integer results.
    pub values: Vec<i64>,
    /// Backend that actually computed the result.
    pub backend: ExecutedBackend,
}

/// Typed errors at the prototype boundary.
#[derive(Debug, PartialEq, Eq)]
pub enum Failure {
    /// Independent numerical contract rejected the input.
    Contract(computing_oracle::Error),
    /// A checked extent exceeded the explicitly bounded research prototype.
    ResourceLimit,
    /// The explicitly required backend cannot handle this host or shape.
    UnsupportedBackend,
    /// Upstream failed internally (panic); no fallback is attempted.
    BackendFailure,
    /// Upstream returned a non-finite, fractional, or out-of-bound value.
    InvalidBackendOutput,
}

impl From<computing_oracle::Error> for Failure {
    fn from(error: computing_oracle::Error) -> Self {
        Self::Contract(error)
    }
}
