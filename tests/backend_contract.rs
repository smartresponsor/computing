//! Contract tests for the unapplied packed-backend seam.
//!
//! These tests do not launch a GPU and they do not accept a provider vector
//! as a GPU result unless its length is exactly `B * M`. A correct-length
//! stand-in is not part of this file. GPU qualification is the ignored test
//! in `computing-ptx-sm75`, which compares a real launch with the CPU oracle.

use std::cell::Cell;

use computing_oracle::backend::{
    capability, default_backend, enforce_device_budget, execute, packed_index_bound, parse_backend,
    parse_format, prepare_pentary, prepare_ternary, prepare_ternary_bytes, sha256, BackendId,
    ExecuteRequest, PackedGpu, PreparedWeights, CPU_ORACLE, MAX_DEVICE_BYTES, PTX_PACKED_SM75_V1,
    TERNARY_FORMAT,
};
use computing_oracle::codec::{unpack_pentary, unpack_ternary, PENTARY_MAX_CODE, TERNARY_MAX_CODE};
use computing_oracle::{
    gemm_pentary, gemm_ternary, Activations, Error, Pentary, PentaryWeights, Ternary,
    TernaryWeights,
};

fn ternary(values: &[i8]) -> Vec<Ternary> {
    values
        .iter()
        .map(|value| Ternary::try_from(*value).unwrap())
        .collect()
}

fn pentary(values: &[i8]) -> Vec<Pentary> {
    values
        .iter()
        .map(|value| Pentary::try_from(*value).unwrap())
        .collect()
}

fn request<'a>(
    backend: BackendId,
    fallback: bool,
    activations: &'a [i8],
    batch: usize,
    prepared: &'a PreparedWeights,
) -> ExecuteRequest<'a> {
    ExecuteRequest {
        backend,
        cpu_fallback: fallback,
        activations,
        batch,
        prepared,
    }
}

#[derive(Clone, Copy)]
enum ProbeMode {
    Unavailable,
    Fault,
    Short,
    Long,
}

struct Probe {
    hits: Cell<u32>,
    mode: ProbeMode,
}

impl PackedGpu for Probe {
    fn execute(
        &self,
        _prepared: &PreparedWeights,
        _activations: &[i8],
        _batch: usize,
    ) -> Result<Vec<i64>, Error> {
        self.hits.set(self.hits.get() + 1);
        match self.mode {
            ProbeMode::Unavailable => Err(Error::BackendUnavailable {
                id: PTX_PACKED_SM75_V1,
                reason: "probe",
            }),
            ProbeMode::Fault => Err(Error::BackendFault {
                id: PTX_PACKED_SM75_V1,
                reason: "probe fault",
            }),
            ProbeMode::Short => Ok(vec![1]),
            ProbeMode::Long => Ok(vec![157, 40, 1]),
        }
    }
}

fn probe(mode: ProbeMode) -> Probe {
    Probe {
        hits: Cell::new(0),
        mode,
    }
}

#[test]
fn default_backend_is_the_cpu_oracle() {
    assert_eq!(default_backend(), BackendId::CpuOracle);
    assert_eq!(default_backend().as_str(), CPU_ORACLE);
    let cpu = capability(BackendId::CpuOracle);
    let packed = capability(BackendId::PtxPackedSm75V1);
    assert!(cpu.exact_i64 && !cpu.float_in_kernel && !cpu.production_ready);
    assert!(cpu.sm.is_none() && cpu.packed_formats.is_empty());
    assert!(packed.exact_i64 && !packed.float_in_kernel && !packed.production_ready);
    assert_eq!(packed.sm, Some((7, 5)));
    assert_eq!(packed.max_device_bytes, Some(MAX_DEVICE_BYTES));
    assert!(packed.packed_formats.contains(&TERNARY_FORMAT));
}

#[test]
fn parser_rejects_float_and_unpacked_ids() {
    assert_eq!(parse_backend(CPU_ORACLE).unwrap(), BackendId::CpuOracle);
    assert_eq!(
        parse_backend(PTX_PACKED_SM75_V1).unwrap(),
        BackendId::PtxPackedSm75V1
    );
    assert_eq!(
        parse_backend("cublas"),
        Err(Error::UnsupportedBackend { id: "cublas" })
    );
    assert_eq!(
        parse_backend("ptx-unpacked-sm75-v0"),
        Err(Error::UnsupportedBackend {
            id: "ptx-unpacked-sm75-v0",
        })
    );
    assert_eq!(parse_format("other"), Err(Error::UnknownFormat));
}

#[test]
fn sha256_matches_known_digests() {
    assert_eq!(
        sha256(b""),
        hex("e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855")
    );
    assert_eq!(
        sha256(b"abc"),
        hex("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
    );
}

#[test]
fn canonical_tail_and_invalid_code_fail_before_execute() {
    let prepared = prepare_ternary_bytes(&[146], 1, 4).unwrap();
    assert_eq!(prepared.payload(), &[146]);
    let decoded: Vec<i8> = unpack_ternary(146)
        .unwrap()
        .iter()
        .take(4)
        .map(|weight| i8::try_from(weight.value()).unwrap())
        .collect();
    assert_eq!(decoded, vec![1, -1, 0, 1]);
    assert_eq!(
        prepare_ternary_bytes(&[65], 1, 4).unwrap_err(),
        Error::NonCanonicalTail {
            codec: "ternary-base3",
            byte_index: 0,
            digit_index: 4,
            digit: 0,
        }
    );
    assert!(matches!(
        prepare_ternary_bytes(&[243], 1, 5).unwrap_err(),
        Error::InvalidCode { code: 243, .. }
    ));
    assert!(matches!(
        prepare_ternary_bytes(&[255], 1, 5).unwrap_err(),
        Error::InvalidCode { code: 255, .. }
    ));
}

#[test]
fn cpu_path_matches_the_published_ternary_example() {
    let weights = ternary(&[1, -1, 0, 1, -1, -1, 1, 0]);
    let prepared = prepare_ternary(&weights, 2, 4).unwrap();
    assert!(!prepared.uploaded());
    assert_eq!(prepared.device_bytes(), 0);
    let executed = execute(
        request(default_backend(), false, &[10, -20, 30, 127], 1, &prepared),
        None,
    )
    .unwrap();
    assert_eq!(executed.backend_id, BackendId::CpuOracle);
    assert_eq!(executed.y, vec![157, 40]);
    assert!(!executed.gpu_output_attached);
}

#[test]
fn pentary_cpu_path_matches_the_extreme_dot() {
    let weights = pentary(&[-2, 2, 2, -2]);
    let prepared = prepare_pentary(&weights, 1, 4).unwrap();
    let executed = execute(
        request(default_backend(), false, &[-128, 127, -1, 1], 1, &prepared),
        None,
    )
    .unwrap();
    assert_eq!(executed.backend_id, BackendId::CpuOracle);
    assert_eq!(executed.y, vec![506]);
    assert!(!executed.gpu_output_attached);
    assert_eq!(prepared.device_bytes(), 0);
}

#[test]
fn missing_provider_falls_back_only_when_asked() {
    let weights = ternary(&[1, -1, 0, 1, -1, -1, 1, 0]);
    let prepared = prepare_ternary(&weights, 2, 4).unwrap();
    let activations = &[10_i8, -20, 30, 127];
    let missing = execute(
        request(BackendId::PtxPackedSm75V1, false, activations, 1, &prepared),
        None,
    )
    .unwrap_err();
    assert_eq!(
        missing,
        Error::BackendUnavailable {
            id: PTX_PACKED_SM75_V1,
            reason: "no packed gpu provider linked",
        }
    );
    let fallback = execute(
        request(BackendId::PtxPackedSm75V1, true, activations, 1, &prepared),
        None,
    )
    .unwrap();
    assert_eq!(fallback.backend_id, BackendId::CpuOracle);
    assert_eq!(fallback.y, vec![157, 40]);
    assert!(!fallback.gpu_output_attached);
}

#[test]
fn short_provider_output_is_rejected_with_fallback_enabled() {
    let weights = ternary(&[1, -1, 0, 1, -1, -1, 1, 0]);
    let prepared = prepare_ternary(&weights, 2, 4).unwrap();
    let provider = probe(ProbeMode::Short);
    let error = execute(
        request(
            BackendId::PtxPackedSm75V1,
            true,
            &[10, -20, 30, 127],
            1,
            &prepared,
        ),
        Some(&provider),
    )
    .unwrap_err();
    assert_eq!(provider.hits.get(), 1);
    assert_eq!(
        error,
        Error::LengthMismatch {
            what: "provider-output",
            expected: 2,
            actual: 1,
        }
    );
}

#[test]
fn long_provider_output_is_rejected_with_fallback_enabled() {
    let weights = ternary(&[1, -1, 0, 1, -1, -1, 1, 0]);
    let prepared = prepare_ternary(&weights, 2, 4).unwrap();
    let provider = probe(ProbeMode::Long);
    let error = execute(
        request(
            BackendId::PtxPackedSm75V1,
            true,
            &[10, -20, 30, 127],
            1,
            &prepared,
        ),
        Some(&provider),
    )
    .unwrap_err();
    assert_eq!(provider.hits.get(), 1);
    assert_eq!(
        error,
        Error::LengthMismatch {
            what: "provider-output",
            expected: 2,
            actual: 3,
        }
    );
}

#[test]
fn backend_unavailable_is_the_only_fallback_and_reaches_the_provider() {
    let weights = ternary(&[1, -1, 0, 1, -1, -1, 1, 0]);
    let prepared = prepare_ternary(&weights, 2, 4).unwrap();
    let activations = &[10_i8, -20, 30, 127];
    let down = probe(ProbeMode::Unavailable);
    let error = execute(
        request(BackendId::PtxPackedSm75V1, false, activations, 1, &prepared),
        Some(&down),
    )
    .unwrap_err();
    assert_eq!(down.hits.get(), 1);
    assert_eq!(
        error,
        Error::BackendUnavailable {
            id: PTX_PACKED_SM75_V1,
            reason: "probe",
        }
    );
    let again = probe(ProbeMode::Unavailable);
    let fallback = execute(
        request(BackendId::PtxPackedSm75V1, true, activations, 1, &prepared),
        Some(&again),
    )
    .unwrap();
    assert_eq!(again.hits.get(), 1);
    assert_eq!(fallback.backend_id, BackendId::CpuOracle);
    assert_eq!(fallback.y, vec![157, 40]);
    assert!(!fallback.gpu_output_attached);
}

#[test]
fn resource_limit_and_shape_errors_do_not_call_the_provider() {
    let empty = prepare_ternary(&[], 1, 0).unwrap();
    let provider = probe(ProbeMode::Unavailable);
    let batch = usize::try_from((MAX_DEVICE_BYTES / 8) + 1).unwrap();
    let limited = execute(
        request(BackendId::PtxPackedSm75V1, true, &[], batch, &empty),
        Some(&provider),
    )
    .unwrap_err();
    assert_eq!(provider.hits.get(), 0);
    assert!(matches!(
        limited,
        Error::ResourceLimit {
            cap: MAX_DEVICE_BYTES,
            ..
        }
    ));
    let wide = prepare_ternary(&[], 2, 0).unwrap();
    let overflow = execute(
        request(BackendId::PtxPackedSm75V1, true, &[], usize::MAX, &wide),
        Some(&provider),
    )
    .unwrap_err();
    assert_eq!(provider.hits.get(), 0);
    assert!(matches!(overflow, Error::ShapeOverflow { .. }));
    let mismatch = execute(
        request(
            BackendId::PtxPackedSm75V1,
            true,
            &[1, 2],
            1,
            &prepare_ternary(&ternary(&[1, 0, -1, 1]), 1, 4).unwrap(),
        ),
        Some(&provider),
    )
    .unwrap_err();
    assert_eq!(provider.hits.get(), 0);
    assert!(matches!(
        mismatch,
        Error::LengthMismatch {
            what: "activations",
            ..
        }
    ));
}

#[test]
fn packed_index_bound_rejects_the_u32_mad_and_the_ternary_pad() {
    assert!(matches!(
        packed_index_bound(1 << 24, 1 << 24, 1),
        Err(Error::ShapeOverflow { .. })
    ));
    assert!(matches!(
        packed_index_bound(1, 1, usize::try_from(u32::MAX).unwrap()),
        Err(Error::ShapeOverflow { .. })
    ));
    assert!(packed_index_bound(1, 2, 4).is_ok());
    assert!(packed_index_bound(0, 1, 4).is_ok());
}

#[test]
fn row_stride_overflow_is_shape_overflow() {
    let error = prepare_ternary_bytes(&[], 1, usize::MAX).unwrap_err();
    assert!(matches!(error, Error::ShapeOverflow { .. }));
}

#[test]
fn zero_batch_does_not_require_a_provider() {
    let weights = ternary(&[1, 0, -1, 1]);
    let prepared = prepare_ternary(&weights, 1, 4).unwrap();
    let executed = execute(
        request(BackendId::PtxPackedSm75V1, false, &[], 0, &prepared),
        None,
    )
    .unwrap();
    assert_eq!(executed.backend_id, BackendId::PtxPackedSm75V1);
    assert_eq!(executed.y, [] as [i64; 0]);
    assert!(!executed.gpu_output_attached);
}

#[test]
fn device_budget_rejects_above_64_mib() {
    let error = enforce_device_budget(MAX_DEVICE_BYTES, 1, 0).unwrap_err();
    assert_eq!(
        error,
        Error::ResourceLimit {
            requested: MAX_DEVICE_BYTES + 1,
            cap: MAX_DEVICE_BYTES,
        }
    );
}

#[test]
fn exhaustive_ternary_codes_round_trip_and_match_the_oracle() {
    let mut weights = Vec::new();
    for code in 0..=TERNARY_MAX_CODE {
        let group = unpack_ternary(code).unwrap();
        let prepared = prepare_ternary(&group, 1, 5).unwrap();
        assert_eq!(prepared.payload(), &[code]);
        weights.extend(group);
    }
    let prepared = prepare_ternary(&weights, 243, 5).unwrap();
    assert_eq!(prepared.payload().len(), 243);
    let activations = [1_i8, 3, 9, 27, 81];
    let cpu = execute(
        request(BackendId::CpuOracle, false, &activations, 1, &prepared),
        None,
    )
    .unwrap();
    let direct = gemm_ternary(
        &Activations::new(&activations, 1, 5).unwrap(),
        &TernaryWeights::new(&weights, 243, 5).unwrap(),
    )
    .unwrap();
    assert_eq!(cpu.y, direct);
    assert!(!cpu.gpu_output_attached);
}

#[test]
fn exhaustive_pentary_codes_round_trip_and_match_the_oracle() {
    let mut weights = Vec::new();
    for code in 0..=PENTARY_MAX_CODE {
        let group = unpack_pentary(code).unwrap();
        let prepared = prepare_pentary(&group, 1, 3).unwrap();
        assert_eq!(prepared.payload(), &[code]);
        weights.extend(group);
    }
    let prepared = prepare_pentary(&weights, 125, 3).unwrap();
    assert_eq!(prepared.payload().len(), 125);
    let activations = [1_i8, 3, 9];
    let cpu = execute(
        request(BackendId::CpuOracle, false, &activations, 1, &prepared),
        None,
    )
    .unwrap();
    let direct = gemm_pentary(
        &Activations::new(&activations, 1, 3).unwrap(),
        &PentaryWeights::new(&weights, 125, 3).unwrap(),
    )
    .unwrap();
    assert_eq!(cpu.y, direct);
    assert!(!cpu.gpu_output_attached);
    assert!(matches!(
        computing_oracle::backend::prepare_pentary_bytes(&[125], 1, 3).unwrap_err(),
        Error::InvalidCode { code: 125, .. }
    ));
    assert!(matches!(
        computing_oracle::backend::prepare_pentary_bytes(&[255], 1, 3).unwrap_err(),
        Error::InvalidCode { code: 255, .. }
    ));
}

fn hex(text: &str) -> [u8; 32] {
    let mut out = [0_u8; 32];
    let bytes = text.as_bytes();
    for index in 0..32 {
        out[index] = u8::from_str_radix(
            std::str::from_utf8(&bytes[index * 2..index * 2 + 2]).unwrap(),
            16,
        )
        .unwrap();
    }
    out
}

#[test]
fn severe_backend_fault_does_not_fall_back() {
    let weights = ternary(&[1, -1, 0, 1, -1, -1, 1, 0]);
    let prepared = prepare_ternary(&weights, 2, 4).unwrap();
    let provider = probe(ProbeMode::Fault);
    let error = execute(
        request(
            BackendId::PtxPackedSm75V1,
            true,
            &[10, -20, 30, 127],
            1,
            &prepared,
        ),
        Some(&provider),
    )
    .unwrap_err();
    assert_eq!(provider.hits.get(), 1);
    assert_eq!(
        error,
        Error::BackendFault {
            id: PTX_PACKED_SM75_V1,
            reason: "probe fault"
        }
    );
}
