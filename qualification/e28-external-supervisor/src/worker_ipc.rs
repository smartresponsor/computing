//! Bounded, nonblocking direct-worker IPC for offline supervisor fixtures.
//!
//! No GPU or telemetry commands are selected here. The caller provides a
//! trusted direct executable. The live entry remains statically held.

use crate::process::BoundedChild;
use crate::{JobBinding, Worker, WorkerFault, WorkerMessage, WorkerOutcome, WorkerReport};
use std::cell::RefCell;
use std::fmt::Write as _;
use std::io::{self, Read, Write};
use std::net::Shutdown;
use std::os::fd::OwnedFd;
use std::os::unix::net::UnixStream;
use std::os::unix::process::ExitStatusExt;
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

const LIMIT: usize = 512;

#[derive(PartialEq, Eq)]
enum Phase {
    New,
    Ready,
    Grant,
    Result,
    Closed,
}

#[derive(PartialEq, Eq)]
enum Mode {
    Direct,
    Managed,
    ManagedNumerical,
}

/// One-shot direct worker with a bounded Unix-stream wire protocol.
///
/// A valid result must match the admitted binding byte-for-byte; it becomes
/// visible only after stream EOF and an actual reaped OS status. The policy
/// independently requires zero status. No process descendants are admitted.
pub struct IpcWorker {
    command: Option<Command>,
    start_deadline: Instant,
    child: RefCell<Option<BoundedChild>>,
    stream: Option<UnixStream>,
    input: Vec<u8>,
    binding: Option<JobBinding>,
    job: String,
    phase: Phase,
    eof: bool,
    mode: Mode,
    managed_cleanup: bool,
    verified_values: Option<Vec<i64>>,
}

impl IpcWorker {
    /// Create a one-shot adapter. Does not start any process.
    #[must_use]
    pub fn new(command: Command, start_deadline: Instant) -> Self {
        Self {
            command: Some(command),
            start_deadline,
            child: RefCell::new(None),
            stream: None,
            input: Vec::new(),
            binding: None,
            job: String::new(),
            phase: Phase::New,
            eof: false,
            mode: Mode::Direct,
            managed_cleanup: false,
            verified_values: None,
        }
    }

    /// Create a fixture-only managed-worker relay adapter. The trusted relay
    /// must independently prove native manager exit and cgroup cleanup.
    /// A reaped relay without that evidence never proves worker cleanup.
    #[must_use]
    pub fn new_managed_fixture(command: Command, start_deadline: Instant) -> Self {
        let mut worker = Self::new(command, start_deadline);
        worker.mode = Mode::Managed;
        worker
    }

    /// Exact managed numerical fixture mode: requires the actual values frame,
    /// independently computed expected output and native containment.
    /// Does not authorize live execution or select an executable.
    #[must_use]
    pub fn new_managed_numerical_fixture(command: Command, start_deadline: Instant) -> Self {
        let mut worker = Self::new_managed_fixture(command, start_deadline);
        worker.mode = Mode::ManagedNumerical;
        worker
    }

    /// Actual values accepted from the terminal wire, only after proved zero exit.
    #[must_use]
    pub fn verified_values(&self) -> Option<&[i64]> {
        if self.reaped_exit_code() == Some(0) {
            self.verified_values.as_deref()
        } else {
            None
        }
    }

    fn write_frame(&mut self, frame: &[u8]) -> Result<(), WorkerFault> {
        let stream = self.stream.as_mut().ok_or(WorkerFault)?;
        if stream.write(frame).map_err(|_| WorkerFault)? != frame.len() {
            return Err(WorkerFault);
        }
        Ok(())
    }

    fn read_available(&mut self) -> Result<(), WorkerFault> {
        let stream = self.stream.as_mut().ok_or(WorkerFault)?;
        let mut chunk = [0_u8; LIMIT + 1];
        // Each successful read increases the bounded buffer or observes EOF.
        // A continuously-writing peer can never monopolize the polling loop.
        while !self.eof {
            match stream.read(&mut chunk) {
                Ok(0) => self.eof = true,
                Ok(n) => {
                    if self.input.len() + n > LIMIT {
                        return Err(WorkerFault);
                    }
                    self.input.extend_from_slice(&chunk[..n]);
                }
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => break,
                Err(_) => return Err(WorkerFault),
            }
        }
        Ok(())
    }

    fn invalid(&mut self) -> WorkerMessage {
        self.phase = Phase::Closed;
        WorkerMessage::Invalid
    }

    fn terminal(&mut self) -> Option<WorkerMessage> {
        let mut expected = format!("RESULT {} PASS 0 0\n", self.job);
        let result_len = expected.len();
        if self.mode == Mode::ManagedNumerical {
            let Some(values) = self.binding.as_ref().and_then(numerical_values) else {
                return Some(self.invalid());
            };
            expected.push_str(&values_frame(&values));
        }
        let expected = expected.as_bytes();
        if self.input.len() < expected.len() {
            if !expected.starts_with(&self.input) || self.eof {
                return Some(self.invalid());
            }
            return None;
        }
        if !self.input.starts_with(expected) {
            return Some(self.invalid());
        }
        let extra = &self.input[expected.len()..];
        if self.mode == Mode::Direct && !extra.is_empty() {
            return Some(self.invalid());
        }
        if !self.eof {
            return None;
        }
        if self.mode != Mode::Direct && !valid_containment(extra) {
            return Some(self.invalid());
        }
        // Defer the result until exact child reaping; no synthetic exit code.
        if self.is_alive() {
            return None;
        }
        if self.mode == Mode::ManagedNumerical {
            let actual = std::str::from_utf8(&self.input[result_len..expected.len()])
                .ok()
                .and_then(|line| line.strip_prefix("VALUES "))
                .and_then(|line| line.strip_suffix('\n'))
                .and_then(|line| {
                    line.split(' ')
                        .map(str::parse::<i64>)
                        .collect::<Result<Vec<_>, _>>()
                        .ok()
                });
            let Some(actual) = actual else {
                return Some(self.invalid());
            };
            // Exact canonical wire comparison above independently bound every value.
            self.verified_values = Some(actual);
        }
        self.managed_cleanup = self.mode != Mode::Direct;
        let Some(binding) = self.binding.take() else {
            return Some(self.invalid());
        };
        self.phase = Phase::Closed;
        Some(WorkerMessage::Finished(WorkerReport {
            binding,
            outcome: WorkerOutcome::Pass,
            cleanup_errors: Vec::new(),
            live_bytes_after_close: 0,
        }))
    }
}

// The relay is trusted fixture code, not a cryptographic verifier. Its
// terminal witness has one canonical line and cannot be supplied by the
// inner worker: the relay validates that worker stream separately.
fn valid_containment(bytes: &[u8]) -> bool {
    let Ok(text) = std::str::from_utf8(bytes) else {
        return false;
    };
    let Some(line) = text.strip_suffix('\n') else {
        return false;
    };
    let fields: Vec<_> = line.split(' ').collect();
    if fields.len() != 6 || fields[0] != "CONTAINED" || fields[5] != "ZERO" {
        return false;
    }
    let id = fields[1];
    let canonical_number = |value: &str| {
        !value.is_empty() && !value.starts_with('0') && value.bytes().all(|b| b.is_ascii_digit())
    };
    id.len() == 32
        && id != "00000000000000000000000000000000"
        && id
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        && canonical_number(fields[2])
        && fields[2].parse::<u32>().is_ok_and(|pid| pid > 1)
        && canonical_number(fields[3])
        && fields[3].parse::<u64>().is_ok()
        && matches!(fields[4], "empty" | "removed")
}

// Independent tiny scalar fixtures. Digest pins are SHA256 of the little-endian
// signed i64 vector and never extracted from a worker result.
fn numerical_values(binding: &JobBinding) -> Option<Vec<i64>> {
    if binding.pci != "00000000:01:00.0" || binding.launches != 1 {
        return None;
    }
    let (weights, activations, digest): (&[i8], &[i8], [u8; 32]) = match binding.fixture_id.as_str()
    {
        "e28-ternary-first" => (
            &[1, -1, 0, 1, -1, -1, 1, 0],
            &[10, -20, 30, 127],
            [
                0xc6, 0x84, 0xe8, 0x9b, 0x05, 0xe7, 0x00, 0x67, 0x41, 0x97, 0x8a, 0xaa, 0x98, 0x7b,
                0x4d, 0x88, 0xd0, 0x30, 0x2a, 0xdb, 0x6a, 0x1e, 0x21, 0x72, 0x6b, 0x11, 0x2e, 0xed,
                0x40, 0x13, 0x9e, 0xee,
            ],
        ),
        "e28-pentary-extreme" => (
            &[-2, 2, 2, -2],
            &[-128, 127, -1, 1],
            [
                0x99, 0x18, 0x0b, 0xbe, 0x32, 0x68, 0x56, 0x2a, 0x38, 0x08, 0x38, 0xe8, 0x70, 0xa5,
                0x7c, 0x4a, 0x17, 0x51, 0x1d, 0xb7, 0xa1, 0xa5, 0xac, 0x9d, 0x37, 0xa1, 0x64, 0x73,
                0x5a, 0x03, 0xbb, 0x85,
            ],
        ),
        _ => return None,
    };
    if binding.output_sha256 != digest {
        return None;
    }
    Some(
        weights
            .chunks_exact(activations.len())
            .map(|row| {
                row.iter()
                    .zip(activations)
                    .map(|(&w, &a)| i64::from(w) * i64::from(a))
                    .sum()
            })
            .collect(),
    )
}

fn values_frame(values: &[i64]) -> String {
    format!(
        "VALUES {}\n",
        values
            .iter()
            .map(ToString::to_string)
            .collect::<Vec<_>>()
            .join(" ")
    )
}

fn token(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 80
        && value
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b":._-".contains(&b))
}

fn wire_job(binding: &JobBinding) -> Result<String, WorkerFault> {
    if ![&binding.session_id, &binding.fixture_id, &binding.pci]
        .into_iter()
        .all(|s| token(s))
        || binding.launches == 0
    {
        return Err(WorkerFault);
    }
    let mut hash = String::with_capacity(64);
    for byte in binding.output_sha256 {
        write!(hash, "{byte:02x}").map_err(|_| WorkerFault)?;
    }
    Ok(format!(
        "{} {} {} {} {}",
        binding.session_id, binding.fixture_id, binding.pci, hash, binding.launches
    ))
}

impl Worker for IpcWorker {
    fn start(&mut self, binding: &JobBinding) -> Result<(), WorkerFault> {
        if self.phase != Phase::New {
            return Err(WorkerFault);
        }
        self.phase = Phase::Closed;
        if self.mode == Mode::ManagedNumerical && numerical_values(binding).is_none() {
            return Err(WorkerFault);
        }
        self.job = wire_job(binding)?;
        let (parent, child) = UnixStream::pair().map_err(|_| WorkerFault)?;
        parent.set_nonblocking(true).map_err(|_| WorkerFault)?;
        let stdin: OwnedFd = child.try_clone().map_err(|_| WorkerFault)?.into();
        let stdout: OwnedFd = child.into();
        let mut command = self.command.take().ok_or(WorkerFault)?;
        command
            .stdin(Stdio::from(stdin))
            .stdout(Stdio::from(stdout))
            .stderr(Stdio::null());
        let process = BoundedChild::spawn_configured(&mut command, self.start_deadline)
            .map_err(|_| WorkerFault)?;
        drop(command);
        *self.child.borrow_mut() = Some(process);
        self.stream = Some(parent);
        self.binding = Some(binding.clone());
        self.write_frame(format!("JOB {}\n", self.job).as_bytes())?;
        self.phase = Phase::Ready;
        Ok(())
    }

    fn poll(&mut self) -> Option<WorkerMessage> {
        if self.phase == Phase::Closed || self.phase == Phase::New {
            return None;
        }
        if self.read_available().is_err() {
            return Some(self.invalid());
        }
        match self.phase {
            Phase::Ready => {
                if !b"READY\n".starts_with(&self.input) {
                    return Some(self.invalid());
                }
                if self.input == b"READY\n" && !self.eof {
                    self.input.clear();
                    self.phase = Phase::Grant;
                    Some(WorkerMessage::Ready)
                } else if self.eof {
                    Some(self.invalid())
                } else {
                    None
                }
            }
            Phase::Result => self.terminal(),
            _ => None,
        }
    }

    fn allow_launch(&mut self) -> Result<(), WorkerFault> {
        if self.phase != Phase::Grant {
            return Err(WorkerFault);
        }
        self.read_available()?;
        if self.eof || !self.input.is_empty() {
            return Err(WorkerFault);
        }
        self.write_frame(b"GO\n")?;
        self.phase = Phase::Result;
        Ok(())
    }

    fn is_alive(&self) -> bool {
        self.child
            .borrow_mut()
            .as_mut()
            .is_some_and(|child| !matches!(child.sample_exit(), Ok(Some(_))))
    }

    fn reaped_exit_code(&self) -> Option<i32> {
        let mut child = self.child.borrow_mut();
        let exit = child.as_mut()?.sample_exit().ok()??;
        if self.mode != Mode::Direct {
            // Merely reaping the outer relay says nothing about the managed
            // inner worker. Only a verified terminal witness and relay exit
            // zero permit the worker exit to be reported.
            return (self.managed_cleanup && exit.success()).then_some(0);
        }
        exit.code().or_else(|| exit.signal().map(|signal| -signal))
    }

    fn terminate(&mut self) {
        let _ = self.write_frame(b"STOP\n");
        if let Some(stream) = &self.stream {
            let _ = stream.shutdown(Shutdown::Write);
        }
    }

    fn kill(&mut self) {
        if let Some(child) = self.child.borrow_mut().as_mut() {
            let _ = child.kill_and_reap_until(Instant::now());
        }
    }

    fn join_ms(&mut self, grace_ms: u64) {
        if let Some(child) = self.child.borrow_mut().as_mut() {
            let now = Instant::now();
            let end = now
                .checked_add(Duration::from_millis(grace_ms))
                .unwrap_or(now);
            let _ = child.wait_until(end);
        }
    }
}
