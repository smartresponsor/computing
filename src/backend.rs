//! Backend seam for the exact i64 GEMM contract.
//!
//! The default backend is the CPU oracle. `ptx-packed-sm75-v1` is an explicit
//! opt-in. This module does not link CUDA, does not select a backend from
//! timings, and does not label the packed backend production-ready.
//!
//! Packed bytes are row-wise base 3 (five digits per byte) or base 5 (three
//! digits per byte). The first weight in a group is the least significant
//! digit. A short tail is padded with the zero-weight digit. Invalid codes
//! and non-canonical tails return a typed error before execution.
//!
//! The optional crate `computing-ptx-sm75` is the CUDA Driver API loader.
//! This module does not call it. A provider result is accepted only when its
//! length is exactly `B * M`. A short or long vector is [`Error::LengthMismatch`]
//! and is not a GPU result. Fallback runs only for [`Error::BackendUnavailable`].
//!
//! Address rule, matching the qualified PTX: thread ids may use `mad.lo.u32`
//! only when `B * M <= 2^32 - 32`. Every byte address is a `mul.wide.u32`
//! plus a `u64` add. Row stride uses checked `cols + (group - 1)`.

use crate::codec::{
    pack_pentary, pack_ternary, unpack_pentary, unpack_ternary, PENTARY_PER_BYTE, TERNARY_PER_BYTE,
};
use crate::contract::{check_len, Error, Pentary, Ternary};
use crate::kernel::{gemm_pentary, gemm_ternary};
use crate::tensor::{Activations, PentaryWeights, TernaryWeights};

/// Default backend id. CPU oracle, no device.
pub const CPU_ORACLE: &str = "cpu-oracle";
/// Experimental packed PTX id. Not production-ready.
pub const PTX_PACKED_SM75_V1: &str = "ptx-packed-sm75-v1";
/// Canonical ternary format name.
pub const TERNARY_FORMAT: &str = "computing.ternary.base3.rowwise.v1";
/// Canonical pentary format name.
pub const PENTARY_FORMAT: &str = "computing.pentary.base5.rowwise.v1";
/// Device byte cap from the #2652 qualification profile.
pub const MAX_DEVICE_BYTES: u64 = 64 * 1024 * 1024;

/// Named backend. There is no auto id.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BackendId {
    /// Exact scalar oracle. This is the default.
    CpuOracle,
    /// Packed `sm_75` reference. Requires an explicit provider.
    PtxPackedSm75V1,
}

impl BackendId {
    /// Stable id string.
    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::CpuOracle => CPU_ORACLE,
            Self::PtxPackedSm75V1 => PTX_PACKED_SM75_V1,
        }
    }
}

/// The backend used when a request does not name one.
#[must_use]
pub const fn default_backend() -> BackendId {
    BackendId::CpuOracle
}

/// Parse a backend id. Unknown names, including float GEMM ids, are rejected.
///
/// # Errors
///
/// Returns [`Error::UnsupportedBackend`] for any id other than the two names
/// in this module.
pub fn parse_backend(name: &str) -> Result<BackendId, Error> {
    match name {
        CPU_ORACLE => Ok(BackendId::CpuOracle),
        PTX_PACKED_SM75_V1 => Ok(BackendId::PtxPackedSm75V1),
        "cublas" => Err(Error::UnsupportedBackend { id: "cublas" }),
        "ptx-unpacked-sm75-v0" => Err(Error::UnsupportedBackend {
            id: "ptx-unpacked-sm75-v0",
        }),
        _ => Err(Error::UnsupportedBackend { id: "unknown" }),
    }
}

/// Parse a canonical format name.
///
/// # Errors
///
/// Returns [`Error::UnknownFormat`] when `name` is not one of the two v1 ids.
pub fn parse_format(name: &str) -> Result<&'static str, Error> {
    match name {
        TERNARY_FORMAT => Ok(TERNARY_FORMAT),
        PENTARY_FORMAT => Ok(PENTARY_FORMAT),
        _ => Err(Error::UnknownFormat),
    }
}

/// Static capability. `production_ready` is false for every id in this patch.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Capability {
    /// Backend id.
    pub id: BackendId,
    /// The result is exact i64, with no scaling.
    pub exact_i64: bool,
    /// The kernel contains no floating-point arithmetic.
    pub float_in_kernel: bool,
    /// This patch does not promote either backend to production.
    pub production_ready: bool,
    /// `(major, minor)` when the id is a GPU kernel.
    pub sm: Option<(u32, u32)>,
    /// Packed formats this id accepts. Empty for the CPU oracle.
    pub packed_formats: &'static [&'static str],
    /// Device cap. `None` for the CPU oracle.
    pub max_device_bytes: Option<u64>,
}

/// Packed format ids accepted by [`BackendId::PtxPackedSm75V1`].
const PACKED_FORMATS: &[&str] = &[TERNARY_FORMAT, PENTARY_FORMAT];

/// Capability for `id`.
#[must_use]
pub const fn capability(id: BackendId) -> Capability {
    match id {
        BackendId::CpuOracle => Capability {
            id,
            exact_i64: true,
            float_in_kernel: false,
            production_ready: false,
            sm: None,
            packed_formats: &[],
            max_device_bytes: None,
        },
        BackendId::PtxPackedSm75V1 => Capability {
            id,
            exact_i64: true,
            float_in_kernel: false,
            production_ready: false,
            sm: Some((7, 5)),
            packed_formats: PACKED_FORMATS,
            max_device_bytes: Some(MAX_DEVICE_BYTES),
        },
    }
}

/// Canonical packed weights. `device_bytes` stays 0 until a GPU provider
/// uploads them. This crate does not upload.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PreparedWeights {
    backend_id: BackendId,
    format: &'static str,
    kind: &'static str,
    rows: usize,
    cols: usize,
    device_bytes: u64,
    uploaded: bool,
    payload_sha256: [u8; 32],
    payload: Vec<u8>,
}

impl PreparedWeights {
    /// Backend that prepared the bytes.
    #[must_use]
    pub const fn backend_id(&self) -> BackendId {
        self.backend_id
    }

    /// Canonical format name.
    #[must_use]
    pub const fn format(&self) -> &'static str {
        self.format
    }

    /// `"ternary"` or `"pentary"`.
    #[must_use]
    pub const fn kind(&self) -> &'static str {
        self.kind
    }

    /// Row count `M`.
    #[must_use]
    pub const fn rows(&self) -> usize {
        self.rows
    }

    /// Column count `K`.
    #[must_use]
    pub const fn cols(&self) -> usize {
        self.cols
    }

    /// Device bytes currently held. Zero in this crate.
    #[must_use]
    pub const fn device_bytes(&self) -> u64 {
        self.device_bytes
    }

    /// `true` only after a GPU provider uploads the payload.
    #[must_use]
    pub const fn uploaded(&self) -> bool {
        self.uploaded
    }

    /// SHA-256 of the canonical packed bytes.
    #[must_use]
    pub const fn payload_sha256(&self) -> [u8; 32] {
        self.payload_sha256
    }

    /// Canonical packed payload.
    #[must_use]
    pub fn payload(&self) -> &[u8] {
        &self.payload
    }
}

/// Result of one execute. A CPU fallback keeps [`BackendId::CpuOracle`] and
/// `gpu_output_attached == false`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Executed {
    /// Backend that produced `y`.
    pub backend_id: BackendId,
    /// Row-major `Y[B, M]`.
    pub y: Vec<i64>,
    /// `true` only when `y` was returned by a packed GPU provider.
    pub gpu_output_attached: bool,
}

/// One execution request. `cpu_fallback` defaults to false at the call site
/// by leaving the field false. Fallback never relabels a GPU vector.
#[derive(Debug, Clone, Copy)]
pub struct ExecuteRequest<'a> {
    /// Requested backend.
    pub backend: BackendId,
    /// When true, a [`Error::BackendUnavailable`] result may run the CPU oracle.
    pub cpu_fallback: bool,
    /// Row-major `X[B, K]`.
    pub activations: &'a [i8],
    /// Batch count `B`.
    pub batch: usize,
    /// Prepared packed weights.
    pub prepared: &'a PreparedWeights,
}

/// Device-side packed execution. The default crate has no implementation.
pub trait PackedGpu {
    /// Run the prepared packed weights against `activations`.
    ///
    /// # Errors
    ///
    /// Returns [`Error::BackendUnavailable`] when the device cannot run.
    /// A successful vector is a GPU result and must not be replaced.
    fn execute(
        &self,
        prepared: &PreparedWeights,
        activations: &[i8],
        batch: usize,
    ) -> Result<Vec<i64>, Error>;
}

/// Pack logical ternary weights into canonical row-wise bytes.
///
/// # Errors
///
/// Returns [`Error::LengthMismatch`] or [`Error::ShapeOverflow`] when the
/// slice does not match `rows * cols`.
pub fn prepare_ternary(
    weights: &[Ternary],
    rows: usize,
    cols: usize,
) -> Result<PreparedWeights, Error> {
    check_len("weights", rows, cols, weights.len())?;
    let payload = pack_ternary_rows(weights, cols)?;
    decode_ternary(&payload, rows, cols)?;
    Ok(finish(TERNARY_FORMAT, "ternary", rows, cols, payload))
}

/// Pack logical pentary weights into canonical row-wise bytes.
///
/// # Errors
///
/// Returns [`Error::LengthMismatch`] or [`Error::ShapeOverflow`] when the
/// slice does not match `rows * cols`.
pub fn prepare_pentary(
    weights: &[Pentary],
    rows: usize,
    cols: usize,
) -> Result<PreparedWeights, Error> {
    check_len("weights", rows, cols, weights.len())?;
    let payload = pack_pentary_rows(weights, cols)?;
    decode_pentary(&payload, rows, cols)?;
    Ok(finish(PENTARY_FORMAT, "pentary", rows, cols, payload))
}

/// Validate an externally supplied ternary payload.
///
/// # Errors
///
/// Returns [`Error::InvalidCode`], [`Error::NonCanonicalTail`],
/// [`Error::LengthMismatch`], or [`Error::ShapeOverflow`].
pub fn prepare_ternary_bytes(
    payload: &[u8],
    rows: usize,
    cols: usize,
) -> Result<PreparedWeights, Error> {
    decode_ternary(payload, rows, cols)?;
    Ok(finish(
        TERNARY_FORMAT,
        "ternary",
        rows,
        cols,
        payload.to_vec(),
    ))
}

/// Validate an externally supplied pentary payload.
///
/// # Errors
///
/// Returns [`Error::InvalidCode`], [`Error::NonCanonicalTail`],
/// [`Error::LengthMismatch`], or [`Error::ShapeOverflow`].
pub fn prepare_pentary_bytes(
    payload: &[u8],
    rows: usize,
    cols: usize,
) -> Result<PreparedWeights, Error> {
    decode_pentary(payload, rows, cols)?;
    Ok(finish(
        PENTARY_FORMAT,
        "pentary",
        rows,
        cols,
        payload.to_vec(),
    ))
}

/// Bytes a packed device request would allocate: `X + packed W + i64 Y`.
///
/// # Errors
///
/// Returns [`Error::ResourceLimit`] above [`MAX_DEVICE_BYTES`], and
/// [`Error::ShapeOverflow`] when a product does not fit `u64`.
pub fn enforce_device_budget(x_bytes: u64, packed_bytes: u64, y_bytes: u64) -> Result<(), Error> {
    match x_bytes
        .checked_add(packed_bytes)
        .and_then(|sum| sum.checked_add(y_bytes))
    {
        Some(requested) if requested <= MAX_DEVICE_BYTES => Ok(()),
        Some(requested) => Err(Error::ResourceLimit {
            requested,
            cap: MAX_DEVICE_BYTES,
        }),
        None => Err(Error::ResourceLimit {
            requested: u64::MAX,
            cap: MAX_DEVICE_BYTES,
        }),
    }
}

/// Execute `request`.
///
/// `gpu` is required only for [`BackendId::PtxPackedSm75V1`] with a positive
/// batch and a positive row count. `B = 0` or `M = 0` returns an empty vector
/// and does not call the provider. There is no silent unpacked fallback.
///
/// # Errors
///
/// Returns the CPU oracle's shape and overflow errors on the CPU path.
/// A packed request without a provider returns [`Error::BackendUnavailable`]
/// unless `cpu_fallback` is set. Only [`Error::BackendUnavailable`] falls back.
/// [`Error::ResourceLimit`], [`Error::LengthMismatch`], and [`Error::ShapeOverflow`]
/// do not. A provider vector whose length is not exactly `B * M` is
/// [`Error::LengthMismatch`] and is not returned.
pub fn execute(
    request: ExecuteRequest<'_>,
    gpu: Option<&dyn PackedGpu>,
) -> Result<Executed, Error> {
    match request.backend {
        BackendId::CpuOracle => Ok(Executed {
            backend_id: BackendId::CpuOracle,
            y: cpu_from_prepared(request.activations, request.batch, request.prepared)?,
            gpu_output_attached: false,
        }),
        BackendId::PtxPackedSm75V1 => execute_packed(request, gpu),
    }
}

fn execute_packed(
    request: ExecuteRequest<'_>,
    gpu: Option<&dyn PackedGpu>,
) -> Result<Executed, Error> {
    let x_bytes = u64::try_from(request.activations.len()).map_err(|_| Error::ShapeOverflow {
        rows: request.batch,
        cols: request.prepared.cols,
    })?;
    let packed_bytes =
        u64::try_from(request.prepared.payload.len()).map_err(|_| Error::ShapeOverflow {
            rows: request.prepared.rows,
            cols: request.prepared.cols,
        })?;
    let y_len = request
        .batch
        .checked_mul(request.prepared.rows)
        .ok_or(Error::ShapeOverflow {
            rows: request.batch,
            cols: request.prepared.rows,
        })?;
    let y_bytes = u64::try_from(y_len)
        .ok()
        .and_then(|n| n.checked_mul(8))
        .ok_or(Error::ShapeOverflow {
            rows: request.batch,
            cols: request.prepared.rows,
        })?;
    enforce_device_budget(x_bytes, packed_bytes, y_bytes)?;
    packed_index_bound(request.batch, request.prepared.rows, request.prepared.cols)?;
    check_len(
        "activations",
        request.batch,
        request.prepared.cols,
        request.activations.len(),
    )?;
    if request.batch == 0 || request.prepared.rows == 0 {
        return Ok(Executed {
            backend_id: BackendId::PtxPackedSm75V1,
            y: Vec::new(),
            gpu_output_attached: false,
        });
    }
    let Some(provider) = gpu else {
        return fallback(
            Error::BackendUnavailable {
                id: PTX_PACKED_SM75_V1,
                reason: "no packed gpu provider linked",
            },
            request,
        );
    };
    match provider.execute(request.prepared, request.activations, request.batch) {
        Ok(y) if y.len() == y_len => Ok(Executed {
            backend_id: BackendId::PtxPackedSm75V1,
            y,
            gpu_output_attached: true,
        }),
        Ok(y) => Err(Error::LengthMismatch {
            what: "provider-output",
            expected: y_len,
            actual: y.len(),
        }),
        Err(err) => fallback(err, request),
    }
}

/// Reject packed shapes the `sm_75` PTX cannot index with a u32 thread id.
///
/// `B`, `M`, and `K` must fit in `u32`. `B * M` must be at most `2^32 - 32`
/// so `mad.lo.u32` cannot wrap. `K + 4` must fit in `u32` because the ternary
/// kernel adds that pad before dividing by 5. The CPU oracle does not use
/// this gate.
///
/// # Errors
///
/// Returns [`Error::ShapeOverflow`] when any of those bounds fails.
pub fn packed_index_bound(batch: usize, rows: usize, cols: usize) -> Result<(), Error> {
    let b = u32::try_from(batch).map_err(|_| Error::ShapeOverflow { rows: batch, cols })?;
    let m = u32::try_from(rows).map_err(|_| Error::ShapeOverflow { rows, cols })?;
    let k = u32::try_from(cols).map_err(|_| Error::ShapeOverflow { rows, cols })?;
    let nout = u64::from(b)
        .checked_mul(u64::from(m))
        .ok_or(Error::ShapeOverflow {
            rows: batch,
            cols: rows,
        })?;
    if nout > u64::from(u32::MAX - 32) {
        return Err(Error::ShapeOverflow {
            rows: batch,
            cols: rows,
        });
    }
    if cols > 0 && k.checked_add(4).is_none() {
        return Err(Error::ShapeOverflow { rows, cols });
    }
    Ok(())
}

fn fallback(err: Error, request: ExecuteRequest<'_>) -> Result<Executed, Error> {
    if request.cpu_fallback && matches!(err, Error::BackendUnavailable { .. }) {
        return Ok(Executed {
            backend_id: BackendId::CpuOracle,
            y: cpu_from_prepared(request.activations, request.batch, request.prepared)?,
            gpu_output_attached: false,
        });
    }
    Err(err)
}

fn cpu_from_prepared(
    activations: &[i8],
    batch: usize,
    prepared: &PreparedWeights,
) -> Result<Vec<i64>, Error> {
    let x = Activations::new(activations, batch, prepared.cols)?;
    match prepared.kind {
        "ternary" => {
            let weights = decode_ternary(&prepared.payload, prepared.rows, prepared.cols)?;
            let view = TernaryWeights::new(&weights, prepared.rows, prepared.cols)?;
            gemm_ternary(&x, &view)
        }
        "pentary" => {
            let weights = decode_pentary(&prepared.payload, prepared.rows, prepared.cols)?;
            let view = PentaryWeights::new(&weights, prepared.rows, prepared.cols)?;
            gemm_pentary(&x, &view)
        }
        _ => Err(Error::UnknownFormat),
    }
}

fn finish(
    format: &'static str,
    kind: &'static str,
    rows: usize,
    cols: usize,
    payload: Vec<u8>,
) -> PreparedWeights {
    let payload_sha256 = sha256(&payload);
    PreparedWeights {
        backend_id: BackendId::PtxPackedSm75V1,
        format,
        kind,
        rows,
        cols,
        device_bytes: 0,
        uploaded: false,
        payload_sha256,
        payload,
    }
}

fn pack_ternary_rows(weights: &[Ternary], cols: usize) -> Result<Vec<u8>, Error> {
    if cols == 0 {
        return Ok(Vec::new());
    }
    let _stride = row_stride(cols, TERNARY_PER_BYTE)?;
    let mut payload = Vec::new();
    for row in weights.chunks(cols) {
        let mut offset = 0;
        while offset < row.len() {
            let mut group = [Ternary::ZERO; TERNARY_PER_BYTE];
            let take = (row.len() - offset).min(TERNARY_PER_BYTE);
            group[..take].copy_from_slice(&row[offset..offset + take]);
            payload.push(pack_ternary(group));
            offset += take;
        }
    }
    Ok(payload)
}

fn pack_pentary_rows(weights: &[Pentary], cols: usize) -> Result<Vec<u8>, Error> {
    if cols == 0 {
        return Ok(Vec::new());
    }
    let _stride = row_stride(cols, PENTARY_PER_BYTE)?;
    let mut payload = Vec::new();
    for row in weights.chunks(cols) {
        let mut offset = 0;
        while offset < row.len() {
            let mut group = [Pentary::ZERO; PENTARY_PER_BYTE];
            let take = (row.len() - offset).min(PENTARY_PER_BYTE);
            group[..take].copy_from_slice(&row[offset..offset + take]);
            payload.push(pack_pentary(group));
            offset += take;
        }
    }
    Ok(payload)
}

fn decode_ternary(payload: &[u8], rows: usize, cols: usize) -> Result<Vec<Ternary>, Error> {
    let row_bytes = row_stride(cols, TERNARY_PER_BYTE)?;
    check_payload(payload, rows, row_bytes, "packed-ternary")?;
    let mut logical = Vec::new();
    if row_bytes == 0 {
        return Ok(logical);
    }
    for (byte_index, code) in payload.iter().copied().enumerate() {
        let weights = unpack_ternary(code)?;
        let start = (byte_index % row_bytes)
            .checked_mul(TERNARY_PER_BYTE)
            .ok_or(Error::ShapeOverflow { rows, cols })?;
        for (slot, weight) in weights.iter().copied().enumerate() {
            if start + slot < cols {
                logical.push(weight);
            } else if weight != Ternary::ZERO {
                return Err(Error::NonCanonicalTail {
                    codec: "ternary-base3",
                    byte_index,
                    digit_index: slot,
                    digit: u8::try_from(weight.value() + 1).unwrap_or(0),
                });
            }
        }
    }
    Ok(logical)
}

fn decode_pentary(payload: &[u8], rows: usize, cols: usize) -> Result<Vec<Pentary>, Error> {
    let row_bytes = row_stride(cols, PENTARY_PER_BYTE)?;
    check_payload(payload, rows, row_bytes, "packed-pentary")?;
    let mut logical = Vec::new();
    if row_bytes == 0 {
        return Ok(logical);
    }
    for (byte_index, code) in payload.iter().copied().enumerate() {
        let weights = unpack_pentary(code)?;
        let start = (byte_index % row_bytes)
            .checked_mul(PENTARY_PER_BYTE)
            .ok_or(Error::ShapeOverflow { rows, cols })?;
        for (slot, weight) in weights.iter().copied().enumerate() {
            if start + slot < cols {
                logical.push(weight);
            } else if weight != Pentary::ZERO {
                return Err(Error::NonCanonicalTail {
                    codec: "pentary-base5",
                    byte_index,
                    digit_index: slot,
                    digit: u8::try_from(weight.value() + 2).unwrap_or(0),
                });
            }
        }
    }
    Ok(logical)
}

fn row_stride(cols: usize, group: usize) -> Result<usize, Error> {
    if group == 0 {
        return Err(Error::ShapeOverflow {
            rows: cols,
            cols: group,
        });
    }
    if cols == 0 {
        return Ok(0);
    }
    let padded = cols.checked_add(group - 1).ok_or(Error::ShapeOverflow {
        rows: cols,
        cols: group,
    })?;
    Ok(padded / group)
}

fn check_payload(
    payload: &[u8],
    rows: usize,
    row_bytes: usize,
    what: &'static str,
) -> Result<(), Error> {
    let expected = rows.checked_mul(row_bytes).ok_or(Error::ShapeOverflow {
        rows,
        cols: row_bytes,
    })?;
    if payload.len() == expected {
        Ok(())
    } else {
        Err(Error::LengthMismatch {
            what,
            expected,
            actual: payload.len(),
        })
    }
}

#[allow(clippy::many_single_char_names)] // SHA-256 working variables a through h
fn sha256_block(hash: &mut [u32; 8], chunk: &[u8; 64], schedule: &[u32; 64]) {
    let (blocks, block_rest) = chunk.as_chunks::<4>();
    debug_assert_eq!(block_rest.len(), 0);
    let mut words = [0_u32; 64];
    for (index, block) in blocks.iter().enumerate() {
        words[index] = u32::from_be_bytes(*block);
    }
    for index in 16..64 {
        let s0 = words[index - 15].rotate_right(7)
            ^ words[index - 15].rotate_right(18)
            ^ (words[index - 15] >> 3);
        let s1 = words[index - 2].rotate_right(17)
            ^ words[index - 2].rotate_right(19)
            ^ (words[index - 2] >> 10);
        words[index] = words[index - 16]
            .wrapping_add(s0)
            .wrapping_add(words[index - 7])
            .wrapping_add(s1);
    }
    let mut a = hash[0];
    let mut b = hash[1];
    let mut c = hash[2];
    let mut d = hash[3];
    let mut e = hash[4];
    let mut f = hash[5];
    let mut g = hash[6];
    let mut h = hash[7];
    for index in 0..64 {
        let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
        let choose = (e & f) ^ (!e & g);
        let t1 = h
            .wrapping_add(s1)
            .wrapping_add(choose)
            .wrapping_add(schedule[index])
            .wrapping_add(words[index]);
        let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
        let majority = (a & b) ^ (a & c) ^ (b & c);
        let t2 = s0.wrapping_add(majority);
        h = g;
        g = f;
        f = e;
        e = d.wrapping_add(t1);
        d = c;
        c = b;
        b = a;
        a = t1.wrapping_add(t2);
    }
    hash[0] = hash[0].wrapping_add(a);
    hash[1] = hash[1].wrapping_add(b);
    hash[2] = hash[2].wrapping_add(c);
    hash[3] = hash[3].wrapping_add(d);
    hash[4] = hash[4].wrapping_add(e);
    hash[5] = hash[5].wrapping_add(f);
    hash[6] = hash[6].wrapping_add(g);
    hash[7] = hash[7].wrapping_add(h);
}

/// SHA-256 of `data`. Used for the prepared-weight handle. No external crate.
///
/// # Panics
///
/// Panics if `data.len()` does not fit in `u64`. Prepared payloads in this
/// contract are bounded by the 64 MiB device cap, so that does not arise here.
#[must_use]
pub fn sha256(data: &[u8]) -> [u8; 32] {
    const K: [u32; 64] = [
        0x428a_2f98,
        0x7137_4491,
        0xb5c0_fbcf,
        0xe9b5_dba5,
        0x3956_c25b,
        0x59f1_11f1,
        0x923f_82a4,
        0xab1c_5ed5,
        0xd807_aa98,
        0x1283_5b01,
        0x2431_85be,
        0x550c_7dc3,
        0x72be_5d74,
        0x80de_b1fe,
        0x9bdc_06a7,
        0xc19b_f174,
        0xe49b_69c1,
        0xefbe_4786,
        0x0fc1_9dc6,
        0x240c_a1cc,
        0x2de9_2c6f,
        0x4a74_84aa,
        0x5cb0_a9dc,
        0x76f9_88da,
        0x983e_5152,
        0xa831_c66d,
        0xb003_27c8,
        0xbf59_7fc7,
        0xc6e0_0bf3,
        0xd5a7_9147,
        0x06ca_6351,
        0x1429_2967,
        0x27b7_0a85,
        0x2e1b_2138,
        0x4d2c_6dfc,
        0x5338_0d13,
        0x650a_7354,
        0x766a_0abb,
        0x81c2_c92e,
        0x9272_2c85,
        0xa2bf_e8a1,
        0xa81a_664b,
        0xc24b_8b70,
        0xc76c_51a3,
        0xd192_e819,
        0xd699_0624,
        0xf40e_3585,
        0x106a_a070,
        0x19a4_c116,
        0x1e37_6c08,
        0x2748_774c,
        0x34b0_bcb5,
        0x391c_0cb3,
        0x4ed8_aa4a,
        0x5b9c_ca4f,
        0x682e_6ff3,
        0x748f_82ee,
        0x78a5_636f,
        0x84c8_7814,
        0x8cc7_0208,
        0x90be_fffa,
        0xa450_6ceb,
        0xbef9_a3f7,
        0xc671_78f2,
    ];
    let mut hash = [
        0x6a09_e667_u32,
        0xbb67_ae85,
        0x3c6e_f372,
        0xa54f_f53a,
        0x510e_527f,
        0x9b05_688c,
        0x1f83_d9ab,
        0x5be0_cd19,
    ];
    let bit_len = u64::try_from(data.len())
        .expect("slice length fits u64")
        .wrapping_mul(8);
    let mut message = Vec::with_capacity(data.len() + 72);
    message.extend_from_slice(data);
    message.push(0x80);
    while message.len() % 64 != 56 {
        message.push(0);
    }
    message.extend_from_slice(&bit_len.to_be_bytes());
    let (chunks, rest) = message.as_chunks::<64>();
    debug_assert_eq!(rest.len(), 0);
    for chunk in chunks {
        sha256_block(&mut hash, chunk, &K);
    }
    let mut out = [0_u8; 32];
    for (index, word) in hash.iter().enumerate() {
        out[index * 4..index * 4 + 4].copy_from_slice(&word.to_be_bytes());
    }
    out
}
