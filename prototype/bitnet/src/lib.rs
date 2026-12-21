//! Process-isolated integration of `BitNet` with the shared prototype API.
#![forbid(unsafe_code)]

use computing_prototype::{
    execute as execute_local, validate_activations, validate_dimensions, validate_request,
    validate_weights, PreparedQuintrit,
};
pub use computing_prototype::{Backend, ExecutedBackend, Failure, Request, ResultMatrix};
use std::fs::{self, File, OpenOptions};
use std::io::{Read, Seek, SeekFrom, Write};
use std::os::unix::fs::DirBuilderExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{Duration, Instant};

static SEQUENCE: AtomicU64 = AtomicU64::new(0);
const DEADLINE: Duration = Duration::from_secs(30);
const SESSION_FRAMES: usize = 64;

/// Outer execution layer. The caller supplies a trusted, locally built worker.
pub struct Executor {
    worker: PathBuf,
}

impl Executor {
    /// Register the bridge by its absolute path.
    ///
    /// # Errors
    /// Fails if the path is not an absolute regular file.
    pub fn new(worker: &Path) -> Result<Self, Failure> {
        if !worker.is_absolute() || !worker.is_file() {
            return Err(Failure::UnsupportedBackend);
        }
        Ok(Self {
            worker: worker.to_path_buf(),
        })
    }

    /// Prepare an immutable weight matrix using an explicitly selected accelerated backend.
    /// The plan borrows this executor and cannot export or import packed bytes.
    /// # Errors
    /// Rejects invalid weights, limits, unsupported shapes/ISA and worker failures.
    pub fn prepare(
        &self,
        backend: Backend,
        weights: &[i8],
        rows: usize,
        cols: usize,
    ) -> Result<PreparedWeights<'_>, Failure> {
        let variant = match backend {
            Backend::Quintrit => {
                PreparedVariant::Quintrit(PreparedQuintrit::new(weights, rows, cols)?)
            }
            Backend::BitNet => {
                validate_weights(weights, rows, cols)?;
                if !bitnet_eligible(Request {
                    activations: &[],
                    weights,
                    batch: 1,
                    rows,
                    cols,
                }) {
                    return Err(Failure::UnsupportedBackend);
                }
                let packed = run_process(
                    &self.worker,
                    [1, rows, cols],
                    Some("--pack-v1"),
                    &[weights],
                    &[],
                    rows * cols / 4,
                )?;
                if packed.iter().any(|v| v & (v >> 1) & 0x55 != 0) {
                    return Err(Failure::InvalidBackendOutput);
                }
                PreparedVariant::BitNet(packed)
            }
            _ => return Err(Failure::UnsupportedBackend),
        };
        Ok(PreparedWeights {
            executor: self,
            variant,
            rows,
            cols,
        })
    }

    /// Execute through the common request and result contract.
    /// Auto retains the original Quintrit/oracle policy until comparative
    /// lab evidence justifies a different automatic choice.
    ///
    /// # Errors
    /// Returns typed contract, resource or backend errors without partial output.
    pub fn execute(&self, backend: Backend, request: Request<'_>) -> Result<ResultMatrix, Failure> {
        if backend != Backend::BitNet {
            return execute_local(backend, request);
        }
        validate_request(request)?;
        if !bitnet_eligible(request) {
            return Err(Failure::UnsupportedBackend);
        }
        let values = run_worker(&self.worker, request)?;
        Ok(ResultMatrix {
            values,
            backend: ExecutedBackend::BitNetAvx2,
        })
    }
}

enum PreparedVariant {
    Quintrit(PreparedQuintrit),
    BitNet(Vec<u8>),
}

/// Immutable prepared weights, scoped to one executor. No global cache or persistent worker.
pub struct PreparedWeights<'a> {
    executor: &'a Executor,
    variant: PreparedVariant,
    rows: usize,
    cols: usize,
}

/// One independent activation matrix in an explicitly bounded group.
#[derive(Clone, Copy, Debug)]
pub struct ActivationBatch<'a> {
    /// Row-major B*K full-range signed i8 activations.
    pub activations: &'a [i8],
    /// Number of rows B.
    pub batch: usize,
}

impl PreparedWeights<'_> {
    /// Retained prepared weight bytes, excluding allocation overhead and execution scratch.
    #[must_use]
    pub fn packed_bytes(&self) -> usize {
        match &self.variant {
            PreparedVariant::Quintrit(p) => p.packed_bytes(),
            PreparedVariant::BitNet(p) => p.len(),
        }
    }

    /// Execute one finite group of independent inputs in order.
    /// `BitNet` launches one worker, transmits the prepared weights once and
    /// retains the original per-frame kernel dispatch. Quintrit uses its
    /// in-process prepared implementation. No background worker or partial
    /// result is returned. Every frame must be supplied before execution.
    /// # Errors
    /// Rejects empty/oversized groups, invalid frames, aggregate resource
    /// overflow, or any backend/worker failure.
    pub fn execute_many(
        &self,
        frames: &[ActivationBatch<'_>],
    ) -> Result<Vec<ResultMatrix>, Failure> {
        if frames.is_empty() {
            return Err(Failure::UnsupportedBackend);
        }
        if frames.len() > SESSION_FRAMES {
            return Err(Failure::ResourceLimit);
        }
        let mut total_batch = 0usize;
        for frame in frames {
            validate_activations(frame.activations, frame.batch, self.rows, self.cols)?;
            if frame.batch == 0 {
                return Err(Failure::UnsupportedBackend);
            }
            total_batch = total_batch
                .checked_add(frame.batch)
                .ok_or(Failure::ResourceLimit)?;
            validate_dimensions(total_batch, self.rows, self.cols)?;
        }
        match &self.variant {
            PreparedVariant::Quintrit(p) => frames
                .iter()
                .map(|f| p.execute(f.activations, f.batch))
                .collect(),
            PreparedVariant::BitNet(packed) => {
                let mut header = Vec::with_capacity(frames.len() * 4);
                for frame in frames {
                    header.extend(
                        u32::try_from(frame.batch)
                            .map_err(|_| Failure::ResourceLimit)?
                            .to_le_bytes()
                            .map(|v| i8::from_ne_bytes([v])),
                    );
                }
                let mut raw: Vec<&[i8]> = Vec::with_capacity(frames.len() + 1);
                raw.push(&header);
                raw.extend(frames.iter().map(|frame| frame.activations));
                let bytes = run_process(
                    &self.executor.worker,
                    [frames.len(), self.rows, self.cols],
                    Some("--session-v1"),
                    &raw,
                    packed,
                    total_batch * self.rows * 8,
                )?;
                let mut offset = 0;
                let mut results = Vec::with_capacity(frames.len());
                for frame in frames {
                    let end = offset + frame.batch * self.rows * 8;
                    let values = decode_output(
                        bytes
                            .get(offset..end)
                            .ok_or(Failure::InvalidBackendOutput)?,
                        self.cols,
                    )?;
                    results.push(ResultMatrix {
                        values,
                        backend: ExecutedBackend::BitNetAvx2,
                    });
                    offset = end;
                }
                if offset != bytes.len() {
                    return Err(Failure::InvalidBackendOutput);
                }
                Ok(results)
            }
        }
    }

    /// Execute a new activation matrix against the original immutable weights.
    /// # Errors
    /// Returns the same input/resource/backend failures as explicit one-shot execution.
    pub fn execute(&self, activations: &[i8], batch: usize) -> Result<ResultMatrix, Failure> {
        match &self.variant {
            PreparedVariant::Quintrit(p) => p.execute(activations, batch),
            PreparedVariant::BitNet(packed) => {
                validate_activations(activations, batch, self.rows, self.cols)?;
                if batch == 0 {
                    return Err(Failure::UnsupportedBackend);
                }
                let bytes = run_process(
                    &self.executor.worker,
                    [batch, self.rows, self.cols],
                    Some("--prepared-v1"),
                    &[activations],
                    packed,
                    batch * self.rows * 8,
                )?;
                Ok(ResultMatrix {
                    values: decode_output(&bytes, self.cols)?,
                    backend: ExecutedBackend::BitNetAvx2,
                })
            }
        }
    }
}

fn bitnet_eligible(request: Request<'_>) -> bool {
    #[cfg(target_arch = "x86_64")]
    let supported = std::is_x86_feature_detected!("avx2")
        && std::is_x86_feature_detected!("fma")
        && std::is_x86_feature_detected!("f16c")
        && std::is_x86_feature_detected!("bmi2")
        && std::is_x86_feature_detected!("sse4.2");
    #[cfg(not(target_arch = "x86_64"))]
    let supported = false;
    supported
        && request.batch > 0
        && request.rows > 0
        && request.cols > 0
        && request.cols <= 65_536
        && request.cols.is_multiple_of(128)
}

struct Scratch(PathBuf);
impl Scratch {
    fn new() -> Result<Self, Failure> {
        for _ in 0..32 {
            let seq = SEQUENCE.fetch_add(1, Ordering::Relaxed);
            let path =
                std::env::temp_dir().join(format!("computing-bitnet-{}-{seq}", std::process::id()));
            match fs::DirBuilder::new().mode(0o700).create(&path) {
                Ok(()) => return Ok(Self(path)),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => {}
                Err(_) => return Err(Failure::BackendFailure),
            }
        }
        Err(Failure::BackendFailure)
    }
}
impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_file(self.0.join("input"));
        let _ = fs::remove_file(self.0.join("output"));
        let _ = fs::remove_dir(&self.0);
    }
}
fn create_file(path: &Path) -> Result<File, Failure> {
    OpenOptions::new()
        .read(true)
        .write(true)
        .create_new(true)
        .open(path)
        .map_err(|_| Failure::BackendFailure)
}

fn run_worker(worker: &Path, request: Request<'_>) -> Result<Vec<i64>, Failure> {
    let bytes = run_process(
        worker,
        [request.batch, request.rows, request.cols],
        None,
        &[request.activations, request.weights],
        &[],
        request.batch * request.rows * 8,
    )?;
    decode_output(&bytes, request.cols)
}

fn run_process(
    worker: &Path,
    dimensions: [usize; 3],
    mode: Option<&str>,
    raw: &[&[i8]],
    packed: &[u8],
    expected_bytes: usize,
) -> Result<Vec<u8>, Failure> {
    let scratch = Scratch::new()?;
    let mut input = create_file(&scratch.0.join("input"))?;
    let mut output = create_file(&scratch.0.join("output"))?;
    // i8 -> byte is intentional two's-complement transfer, not numeric conversion.
    for slice in raw {
        let mut chunk = [0u8; 4096];
        for part in slice.chunks(chunk.len()) {
            for (dst, src) in chunk.iter_mut().zip(part) {
                *dst = src.to_ne_bytes()[0];
            }
            input
                .write_all(&chunk[..part.len()])
                .map_err(|_| Failure::BackendFailure)?;
        }
    }
    input
        .write_all(packed)
        .map_err(|_| Failure::BackendFailure)?;
    input
        .seek(SeekFrom::Start(0))
        .map_err(|_| Failure::BackendFailure)?;
    let mut command = Command::new(worker);
    command.args(dimensions.map(|d| d.to_string()));
    if let Some(mode) = mode {
        command.arg(mode);
    }
    let mut child = command
        .current_dir(&scratch.0)
        .env_clear()
        .stdin(Stdio::from(input))
        .stdout(Stdio::from(
            output.try_clone().map_err(|_| Failure::BackendFailure)?,
        ))
        .stderr(Stdio::null())
        .spawn()
        .map_err(|_| Failure::BackendFailure)?;
    let start = Instant::now();
    loop {
        match child.try_wait() {
            Ok(Some(status)) if status.success() => break,
            Ok(None) if start.elapsed() < DEADLINE => std::thread::sleep(Duration::from_millis(2)),
            _ => {
                let _ = child.kill();
                let _ = child.wait();
                return Err(Failure::BackendFailure);
            }
        }
    }
    if output
        .metadata()
        .map_err(|_| Failure::BackendFailure)?
        .len()
        != expected_bytes as u64
    {
        return Err(Failure::InvalidBackendOutput);
    }
    output
        .seek(SeekFrom::Start(0))
        .map_err(|_| Failure::BackendFailure)?;
    let mut bytes = Vec::new();
    bytes
        .try_reserve_exact(expected_bytes)
        .map_err(|_| Failure::ResourceLimit)?;
    bytes.resize(expected_bytes, 0);
    output
        .read_exact(&mut bytes)
        .map_err(|_| Failure::InvalidBackendOutput)?;
    Ok(bytes)
}

fn decode_output(bytes: &[u8], cols: usize) -> Result<Vec<i64>, Failure> {
    let bound = 128 * i64::try_from(cols).map_err(|_| Failure::ResourceLimit)?;
    let mut values = Vec::new();
    values
        .try_reserve_exact(bytes.len() / 8)
        .map_err(|_| Failure::ResourceLimit)?;
    let (chunks, remainder) = bytes.as_chunks::<8>();
    if !remainder.is_empty() {
        return Err(Failure::InvalidBackendOutput);
    }
    for chunk in chunks {
        let value = i64::from_le_bytes(*chunk);
        if !(-bound..=bound).contains(&value) {
            return Err(Failure::InvalidBackendOutput);
        }
        values.push(value);
    }
    Ok(values)
}
