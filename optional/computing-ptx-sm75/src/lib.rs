//! Optional packed `sm_75` backend for an explicit `ptx-packed-sm75-v1` request.
//!
//! `computing-oracle` does not depend on this crate and does not link CUDA.
//! Unsafe code is denied here and allowed only in [`driver`], which is the
//! CUDA Driver API loader. [`PRODUCTION_READY`] is false. Embedding the PTX
//! text is not a launch, and a unit test in this file is not GPU qualification.

#![deny(unsafe_code)]

mod driver;

pub use driver::PtxLoader;

/// Packed reference PTX, ISA 8.5, target `sm_75`.
pub const PTX: &str = include_str!("gemm_i64_packed.ptx");
/// Backend id these bytes belong to.
pub const BACKEND_ID: &str = "ptx-packed-sm75-v1";
/// This crate is not a production kernel.
pub const PRODUCTION_READY: bool = false;
/// Real GPU qualification requires a verified independent hard deadline/telemetry supervisor.
pub const LIVE_QUALIFICATION_ENABLED: bool = false;
/// SHA-256 of [`PTX`], matching the #2652 qualification receipt.
pub const PTX_SHA256: [u8; 32] = [
    0x16, 0x76, 0xe8, 0x06, 0x4e, 0xf2, 0xe1, 0xdb, 0x6d, 0x7f, 0xed, 0x6e, 0x73, 0x17, 0x1b, 0x44,
    0x70, 0xd5, 0x1b, 0xc8, 0x5b, 0x01, 0x3d, 0xd8, 0xe1, 0x5a, 0x19, 0x9e, 0x3e, 0x44, 0xe1, 0x68,
];

/// SHA-256 of the embedded PTX.
#[must_use]
pub fn ptx_sha256() -> [u8; 32] {
    computing_oracle::backend::sha256(PTX.as_bytes())
}

#[cfg(test)]
mod tests {
    use super::{ptx_sha256, PRODUCTION_READY, PTX, PTX_SHA256};

    #[test]
    fn embedded_ptx_matches_the_qualified_hash() {
        const {
            assert!(!PRODUCTION_READY);
        }
        assert_eq!(ptx_sha256(), PTX_SHA256);
    }

    #[test]
    fn embedded_ptx_keeps_both_entries_and_wide_addresses() {
        assert!(PTX.contains(".visible .entry gemm_i64_packed_ternary("));
        assert!(PTX.contains(".visible .entry gemm_i64_packed_pentary("));
        assert!(PTX.contains(".target sm_75"));
        assert!(PTX.contains("mul.wide.u32"));
        assert!(PTX.contains("%tid.x"));
        assert!(!PTX.contains(".reg .b32 %tid"));
        assert!(!PTX.contains(".reg .b32 %ntid"));
        assert!(!PTX.contains(".reg .b32 %ctaid"));
        for opcode in [
            "add.f32",
            "add.f64",
            "mul.f32",
            "mul.f64",
            "mad.rn.f32",
            "div.rn.f32",
            "ex2.approx.f32",
        ] {
            assert!(!PTX.contains(opcode), "{opcode}");
        }
    }
}
