//! Numerical contract types: validated weights and typed errors.
//!
//! Malformed input is an error, never a panic, and there is no silent
//! wrap, saturation, or lossy cast anywhere in this crate.

use core::fmt;

/// Errors returned by contract validation, codecs, and the oracle kernel.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Error {
    /// A weight value outside the admitted set for its kind.
    InvalidWeight {
        /// Weight kind name: `"ternary"` or `"pentary"`.
        kind: &'static str,
        /// The rejected value.
        value: i8,
    },
    /// A packed codec byte outside the valid code range.
    InvalidCode {
        /// Codec name: `"ternary-base3"` or `"pentary-base5"`.
        codec: &'static str,
        /// The rejected byte.
        code: u8,
        /// Largest valid code, inclusive.
        max_valid: u8,
    },
    /// A slice whose length does not match the declared shape.
    LengthMismatch {
        /// What was being validated.
        what: &'static str,
        /// Length required by the shape.
        expected: usize,
        /// Length actually supplied.
        actual: usize,
    },
    /// Inner dimensions of X and W disagree.
    InnerDimensionMismatch {
        /// K declared by the activation matrix X[B, K].
        activations_k: usize,
        /// K declared by the weight matrix W[M, K].
        weights_k: usize,
    },
    /// Checked arithmetic overflowed; the exact result is not representable.
    Overflow,
    /// A shape product (rows * cols) overflowed `usize`.
    ShapeOverflow {
        /// Declared rows.
        rows: usize,
        /// Declared columns.
        cols: usize,
    },
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Error::InvalidWeight { kind, value } => {
                write!(f, "invalid {kind} weight: {value}")
            }
            Error::InvalidCode {
                codec,
                code,
                max_valid,
            } => write!(
                f,
                "invalid {codec} code: {code} (valid range 0..={max_valid})"
            ),
            Error::LengthMismatch {
                what,
                expected,
                actual,
            } => write!(
                f,
                "{what} length mismatch: expected {expected}, got {actual}"
            ),
            Error::InnerDimensionMismatch {
                activations_k,
                weights_k,
            } => write!(
                f,
                "inner dimension mismatch: X has K={activations_k}, W has K={weights_k}"
            ),
            Error::Overflow => write!(f, "exact result overflowed i64"),
            Error::ShapeOverflow { rows, cols } => {
                write!(f, "shape {rows}x{cols} overflows usize")
            }
        }
    }
}

impl std::error::Error for Error {}

/// A ternary weight, exactly one of {-1, 0, 1}.
///
/// Construction is only possible through validation, so an invalid ternary
/// weight is unrepresentable.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub struct Ternary(i8);

impl Ternary {
    /// The admitted values, in ascending order.
    pub const VALUES: [i8; 3] = [-1, 0, 1];

    /// The zero weight.
    pub const ZERO: Self = Self(0);

    /// Exact integer value.
    #[must_use]
    pub fn value(self) -> i64 {
        i64::from(self.0)
    }
}

impl TryFrom<i8> for Ternary {
    type Error = Error;

    fn try_from(value: i8) -> Result<Self, Error> {
        if Self::VALUES.contains(&value) {
            Ok(Self(value))
        } else {
            Err(Error::InvalidWeight {
                kind: "ternary",
                value,
            })
        }
    }
}

impl From<Ternary> for i64 {
    fn from(w: Ternary) -> i64 {
        w.value()
    }
}

/// A pentary weight, exactly one of {-2, -1, 0, 1, 2}.
///
/// Construction is only possible through validation, so an invalid pentary
/// weight is unrepresentable.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub struct Pentary(i8);

impl Pentary {
    /// The admitted values, in ascending order.
    pub const VALUES: [i8; 5] = [-2, -1, 0, 1, 2];

    /// The zero weight.
    pub const ZERO: Self = Self(0);

    /// Exact integer value.
    #[must_use]
    pub fn value(self) -> i64 {
        i64::from(self.0)
    }
}

impl TryFrom<i8> for Pentary {
    type Error = Error;

    fn try_from(value: i8) -> Result<Self, Error> {
        if Self::VALUES.contains(&value) {
            Ok(Self(value))
        } else {
            Err(Error::InvalidWeight {
                kind: "pentary",
                value,
            })
        }
    }
}

impl From<Pentary> for i64 {
    fn from(w: Pentary) -> i64 {
        w.value()
    }
}

/// Validate that `len == rows * cols`, with checked shape arithmetic.
pub(crate) fn check_len(
    what: &'static str,
    rows: usize,
    cols: usize,
    len: usize,
) -> Result<(), Error> {
    let expected = rows
        .checked_mul(cols)
        .ok_or(Error::ShapeOverflow { rows, cols })?;
    if len == expected {
        Ok(())
    } else {
        Err(Error::LengthMismatch {
            what,
            expected,
            actual: len,
        })
    }
}
