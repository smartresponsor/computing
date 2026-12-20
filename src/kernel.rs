//! Exact scalar oracle kernel: Y[B, M] = X[B, K] * W[M, K]^T.
//!
//! This is the reference every future kernel is checked against. It is
//! deliberately naive: i64 accumulation with checked arithmetic, no SIMD,
//! no unsafe, no floating point, no scales. Group scales, quantization,
//! and sparse formats are later packages, not part of E01.
//!
//! Overflow is an error, not a wrap: each term is bounded by
//! |`i8::MIN`| * 2 = 256 in magnitude, and accumulation is checked, so a
//! result that does not fit i64 returns [`Error::Overflow`].

use crate::contract::Error;
use crate::tensor::{Activations, PentaryWeights, TernaryWeights};

fn dot<W: Copy + Into<i64>>(x: &[i8], w: &[W]) -> Result<i64, Error> {
    debug_assert_eq!(x.len(), w.len());
    let mut acc: i64 = 0;
    for (xi, wi) in x.iter().zip(w.iter()) {
        let term = i64::from(*xi)
            .checked_mul((*wi).into())
            .ok_or(Error::Overflow)?;
        acc = acc.checked_add(term).ok_or(Error::Overflow)?;
    }
    Ok(acc)
}

fn gemm<'a, W: Copy + Into<i64> + 'a>(
    x: &Activations<'_>,
    weight_rows: usize,
    weights_k: usize,
    row: impl Fn(usize) -> &'a [W],
) -> Result<Vec<i64>, Error> {
    if x.cols() != weights_k {
        return Err(Error::InnerDimensionMismatch {
            activations_k: x.cols(),
            weights_k,
        });
    }
    let out_len = x
        .rows()
        .checked_mul(weight_rows)
        .ok_or(Error::ShapeOverflow {
            rows: x.rows(),
            cols: weight_rows,
        })?;
    let mut y = Vec::with_capacity(out_len);
    for b in 0..x.rows() {
        for m in 0..weight_rows {
            y.push(dot(x.row(b), row(m))?);
        }
    }
    Ok(y)
}

/// Exact ternary GEMV/GEMM oracle.
///
/// `x` is X[B, K] with INT8 activations, `w` is W[M, K] with ternary
/// weights. Returns Y[B, M] in row-major order. B = 1 is GEMV, B > 1 is
/// GEMM; both use the same exact path. Zero B or M yields an empty vector,
/// zero K yields exact zeros.
///
/// # Errors
///
/// Returns [`Error::InnerDimensionMismatch`] if the K dimensions disagree,
/// [`Error::ShapeOverflow`] if B * M overflows, or [`Error::Overflow`] if
/// the exact result does not fit i64.
pub fn gemm_ternary(x: &Activations<'_>, w: &TernaryWeights<'_>) -> Result<Vec<i64>, Error> {
    gemm(x, w.rows(), w.cols(), |m| w.row(m))
}

/// Exact pentary GEMV/GEMM oracle.
///
/// `x` is X[B, K] with INT8 activations, `w` is W[M, K] with pentary
/// weights. Returns Y[B, M] in row-major order. B = 1 is GEMV, B > 1 is
/// GEMM; both use the same exact path. Zero B or M yields an empty vector,
/// zero K yields exact zeros.
///
/// # Errors
///
/// Returns [`Error::InnerDimensionMismatch`] if the K dimensions disagree,
/// [`Error::ShapeOverflow`] if B * M overflows, or [`Error::Overflow`] if
/// the exact result does not fit i64.
pub fn gemm_pentary(x: &Activations<'_>, w: &PentaryWeights<'_>) -> Result<Vec<i64>, Error> {
    gemm(x, w.rows(), w.cols(), |m| w.row(m))
}
