//! Exact scalar oracle harness for Computing (package E01).
//!
//! Scope, per the owner GO of 2026-12-19 recorded in
//! `docs/owner-decisions.md`: validated ternary/pentary weight contracts,
//! exact base-3/base-5 packed codecs, and a naive i64 GEMV/GEMM oracle for
//! Y[B, M] = X[B, K] * W[M, K]^T with INT8 activations.
//!
//! Explicitly out of scope here: SIMD/AVX kernels, benchmarks, performance
//! claims, group scales, quantization, sparse formats, and any claim of
//! canonical Rust profile qualification (PAQ-12 remains deferred).

#![forbid(unsafe_code)]

pub mod backend;
pub mod codec;
pub mod contract;
pub mod kernel;
pub mod tensor;

pub use backend::{
    default_backend, packed_index_bound, BackendId, Capability, Executed, PreparedWeights,
};
pub use contract::{Error, Pentary, Ternary};
pub use kernel::{gemm_pentary, gemm_ternary};
pub use tensor::{Activations, PentaryWeights, TernaryWeights};
