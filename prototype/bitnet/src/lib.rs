//! Process-isolated integration of `BitNet` with the shared prototype API.
#![forbid(unsafe_code)]

use computing_prototype::{execute as execute_local, validate_request};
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
    let scratch = Scratch::new()?;
    let mut input = create_file(&scratch.0.join("input"))?;
    let mut output = create_file(&scratch.0.join("output"))?;
    // i8 -> byte is intentional two's-complement transfer, not numeric conversion.
    for slice in [request.activations, request.weights] {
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
        .seek(SeekFrom::Start(0))
        .map_err(|_| Failure::BackendFailure)?;
    let mut child = Command::new(worker)
        .arg(request.batch.to_string())
        .arg(request.rows.to_string())
        .arg(request.cols.to_string())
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
    let elements = request.batch * request.rows; // shared validation checked these.
    if output
        .metadata()
        .map_err(|_| Failure::BackendFailure)?
        .len()
        != (elements * 8) as u64
    {
        return Err(Failure::InvalidBackendOutput);
    }
    output
        .seek(SeekFrom::Start(0))
        .map_err(|_| Failure::BackendFailure)?;
    let bound = 128 * i64::try_from(request.cols).map_err(|_| Failure::ResourceLimit)?;
    let mut values = Vec::new();
    values
        .try_reserve_exact(elements)
        .map_err(|_| Failure::ResourceLimit)?;
    let mut bytes = [0u8; 8];
    for _ in 0..elements {
        output
            .read_exact(&mut bytes)
            .map_err(|_| Failure::InvalidBackendOutput)?;
        let value = i64::from_le_bytes(bytes);
        if !(-bound..=bound).contains(&value) {
            return Err(Failure::InvalidBackendOutput);
        }
        values.push(value);
    }
    Ok(values)
}
