//! Validated dense matrix views: INT8 activations and low-bit weights.
//!
//! Matrices are row-major. Construction validates the backing slice length
//! against the declared shape; after that, indexing inside the kernel is
//! total and cannot panic on shape grounds.
//!
//! Empty-shape semantics are explicit: a matrix may have zero rows or zero
//! columns. GEMV/GEMM then produce an empty output (zero rows or zero
//! output columns) or exact zeros (zero inner dimension K), never an error,
//! as long as the declared shapes are mutually consistent.

use crate::contract::{check_len, Error, Pentary, Ternary};

/// INT8 activation matrix X[B, K], row-major.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Activations<'a> {
    data: &'a [i8],
    rows: usize,
    cols: usize,
}

impl<'a> Activations<'a> {
    /// Validate `data.len() == rows * cols` and build the view.
    ///
    /// # Errors
    ///
    /// Returns [`Error::ShapeOverflow`] if `rows * cols` overflows, or
    /// [`Error::LengthMismatch`] if the slice length differs.
    pub fn new(data: &'a [i8], rows: usize, cols: usize) -> Result<Self, Error> {
        check_len("activations", rows, cols, data.len())?;
        Ok(Self { data, rows, cols })
    }

    /// Number of rows (B).
    #[must_use]
    pub fn rows(&self) -> usize {
        self.rows
    }

    /// Number of columns (K).
    #[must_use]
    pub fn cols(&self) -> usize {
        self.cols
    }

    /// Row `b` as a slice of length K. Caller guarantees `b < rows`.
    pub(crate) fn row(&self, b: usize) -> &'a [i8] {
        &self.data[b * self.cols..(b + 1) * self.cols]
    }
}

/// Ternary weight matrix W[M, K], row-major.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct TernaryWeights<'a> {
    data: &'a [Ternary],
    rows: usize,
    cols: usize,
}

impl<'a> TernaryWeights<'a> {
    /// Validate `data.len() == rows * cols` and build the view.
    ///
    /// # Errors
    ///
    /// Returns [`Error::ShapeOverflow`] if `rows * cols` overflows, or
    /// [`Error::LengthMismatch`] if the slice length differs.
    pub fn new(data: &'a [Ternary], rows: usize, cols: usize) -> Result<Self, Error> {
        check_len("ternary weights", rows, cols, data.len())?;
        Ok(Self { data, rows, cols })
    }

    /// Number of rows (M).
    #[must_use]
    pub fn rows(&self) -> usize {
        self.rows
    }

    /// Number of columns (K).
    #[must_use]
    pub fn cols(&self) -> usize {
        self.cols
    }

    /// Row `m` as a slice of length K. Caller guarantees `m < rows`.
    pub(crate) fn row(&self, m: usize) -> &'a [Ternary] {
        &self.data[m * self.cols..(m + 1) * self.cols]
    }
}

/// Pentary weight matrix W[M, K], row-major.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct PentaryWeights<'a> {
    data: &'a [Pentary],
    rows: usize,
    cols: usize,
}

impl<'a> PentaryWeights<'a> {
    /// Validate `data.len() == rows * cols` and build the view.
    ///
    /// # Errors
    ///
    /// Returns [`Error::ShapeOverflow`] if `rows * cols` overflows, or
    /// [`Error::LengthMismatch`] if the slice length differs.
    pub fn new(data: &'a [Pentary], rows: usize, cols: usize) -> Result<Self, Error> {
        check_len("pentary weights", rows, cols, data.len())?;
        Ok(Self { data, rows, cols })
    }

    /// Number of rows (M).
    #[must_use]
    pub fn rows(&self) -> usize {
        self.rows
    }

    /// Number of columns (K).
    #[must_use]
    pub fn cols(&self) -> usize {
        self.cols
    }

    /// Row `m` as a slice of length K. Caller guarantees `m < rows`.
    pub(crate) fn row(&self, m: usize) -> &'a [Pentary] {
        &self.data[m * self.cols..(m + 1) * self.cols]
    }
}
