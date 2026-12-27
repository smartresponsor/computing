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
    ManagedGuardedInline,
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

    /// Guarded inline fixture mode: exact values, guards and containment.
    /// This does not authorize live work or choose a binary.
    #[must_use]
    pub fn new_managed_guarded_inline(command: Command, start_deadline: Instant) -> Self {
        let mut worker = Self::new_managed_fixture(command, start_deadline);
        worker.mode = Mode::ManagedGuardedInline;
        worker
    }

    fn expected_values(&self, binding: &JobBinding) -> Option<Vec<i64>> {
        match self.mode {
            Mode::ManagedNumerical => numerical_values(binding),
            Mode::ManagedGuardedInline => {
                if binding.session_id != "e28-gold-stage1-inline-guarded-v1"
                    || binding.pci != "00000000:01:00.0"
                    || binding.launches != 1
                {
                    return None;
                }
                let (digest, values) = guarded_inline_case(&binding.fixture_id)?;
                (binding.output_sha256 == digest).then(|| values.to_vec())
            }
            _ => None,
        }
    }

    fn numerical(&self) -> bool {
        matches!(
            self.mode,
            Mode::ManagedNumerical | Mode::ManagedGuardedInline
        )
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
        if self.numerical() {
            let Some(values) = self
                .binding
                .as_ref()
                .and_then(|binding| self.expected_values(binding))
            else {
                return Some(self.invalid());
            };
            expected.push_str(&values_frame(&values));
        }
        let values_end = expected.len();
        if self.mode == Mode::ManagedGuardedInline {
            expected.push_str("GUARDS 1\n");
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
        if self.numerical() {
            let actual = std::str::from_utf8(&self.input[result_len..values_end])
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

type InlineCase = (&'static str, [u8; 32], &'static [i64]);
const GUARDED_INLINE_CASES: [InlineCase; 13] = [
    (
        "e28-ternary-first",
        [
            0xc6, 0x84, 0xe8, 0x9b, 0x05, 0xe7, 0x00, 0x67, 0x41, 0x97, 0x8a, 0xaa, 0x98, 0x7b,
            0x4d, 0x88, 0xd0, 0x30, 0x2a, 0xdb, 0x6a, 0x1e, 0x21, 0x72, 0x6b, 0x11, 0x2e, 0xed,
            0x40, 0x13, 0x9e, 0xee,
        ],
        &[157, 40],
    ),
    (
        "e28-pentary-extreme",
        [
            0x99, 0x18, 0x0b, 0xbe, 0x32, 0x68, 0x56, 0x2a, 0x38, 0x08, 0x38, 0xe8, 0x70, 0xa5,
            0x7c, 0x4a, 0x17, 0x51, 0x1d, 0xb7, 0xa1, 0xa5, 0xac, 0x9d, 0x37, 0xa1, 0x64, 0x73,
            0x5a, 0x03, 0xbb, 0x85,
        ],
        &[506],
    ),
    (
        "g3-batched-ternary",
        [
            0x95, 0x14, 0xb2, 0x65, 0xde, 0xd7, 0xf9, 0x35, 0x09, 0x9d, 0x12, 0x2a, 0xb6, 0x69,
            0xf4, 0x4d, 0xb7, 0x19, 0x54, 0xc2, 0x82, 0x5e, 0x4e, 0x5c, 0xd2, 0x90, 0xfc, 0x57,
            0x1e, 0xf9, 0x75, 0x86,
        ],
        &[-255, 127, 18, -13],
    ),
    (
        "g4-pentary-partial-0",
        [
            0x55, 0x2a, 0x4a, 0x66, 0x08, 0xd3, 0x84, 0x32, 0x7b, 0x04, 0x10, 0xf4, 0xda, 0x0f,
            0x5d, 0xa2, 0x6e, 0x1e, 0x98, 0x3f, 0x02, 0xe8, 0xd6, 0xca, 0x1e, 0x11, 0x5c, 0xd8,
            0x9b, 0xef, 0x08, 0x29,
        ],
        &[40],
    ),
    (
        "g4-pentary-partial-1",
        [
            0x4f, 0x50, 0x75, 0xf4, 0x2d, 0x4d, 0x19, 0xc4, 0xcb, 0xda, 0x4f, 0x04, 0x5e, 0x3d,
            0x82, 0xc7, 0x78, 0xd2, 0x1e, 0xe4, 0x66, 0x15, 0x3b, 0x2d, 0x2a, 0xe9, 0x7e, 0x8c,
            0x40, 0xea, 0x90, 0xcc,
        ],
        &[124],
    ),
    (
        "g5-ternary-positive",
        [
            0x1a, 0xfb, 0x85, 0xf3, 0x71, 0xbc, 0xb8, 0xd2, 0x2b, 0xe9, 0x69, 0x28, 0x65, 0x36,
            0x00, 0x93, 0x4d, 0x88, 0x38, 0xf6, 0xfd, 0x4e, 0xe3, 0x73, 0x2d, 0x4d, 0xd5, 0xa3,
            0x22, 0xb3, 0x64, 0x11,
        ],
        &[81280],
    ),
    (
        "g5-ternary-negative",
        [
            0x24, 0x32, 0xf9, 0x2b, 0x44, 0x19, 0xe2, 0x8a, 0x86, 0xfc, 0xca, 0x87, 0xb5, 0x42,
            0x6f, 0x37, 0x38, 0xa2, 0x6e, 0x7e, 0x29, 0xa5, 0xe4, 0x5f, 0x2b, 0x7f, 0x52, 0x37,
            0xe6, 0x4c, 0x16, 0xb3,
        ],
        &[81920],
    ),
    (
        "g5-pentary-negative",
        [
            0x24, 0x32, 0xf9, 0x2b, 0x44, 0x19, 0xe2, 0x8a, 0x86, 0xfc, 0xca, 0x87, 0xb5, 0x42,
            0x6f, 0x37, 0x38, 0xa2, 0x6e, 0x7e, 0x29, 0xa5, 0xe4, 0x5f, 0x2b, 0x7f, 0x52, 0x37,
            0xe6, 0x4c, 0x16, 0xb3,
        ],
        &[81920],
    ),
    (
        "g6-ternary-tail",
        [
            0x62, 0xbd, 0x05, 0x38, 0x95, 0x06, 0x3e, 0xb4, 0x2c, 0x88, 0x79, 0xd7, 0x1f, 0xdd,
            0x1e, 0x4e, 0x37, 0xcf, 0x84, 0xcc, 0xe0, 0xb2, 0x2f, 0x3c, 0xdd, 0xc9, 0x49, 0x38,
            0x9b, 0x32, 0x97, 0x72,
        ],
        &[
            -40, -98, -47, -69, 69, -23, -81, -64, -52, 52, -6, -64, -81, -35, 35,
        ],
    ),
    (
        "g7-pentary-tail",
        [
            0x5f, 0x6c, 0x05, 0x5c, 0x36, 0xcc, 0xc2, 0x6e, 0x0d, 0x80, 0x9b, 0x4d, 0x96, 0x98,
            0xe3, 0x76, 0x4b, 0x78, 0xdb, 0x45, 0xb3, 0xa8, 0xdc, 0xe9, 0x94, 0x40, 0x1e, 0x31,
            0x81, 0xa3, 0xc3, 0x54,
        ],
        &[-375, 94],
    ),
    (
        "g8-zero-k",
        [
            0x17, 0xb0, 0x76, 0x1f, 0x87, 0xb0, 0x81, 0xd5, 0xcf, 0x10, 0x75, 0x7c, 0xcc, 0x89,
            0xf1, 0x2b, 0xe3, 0x55, 0xc7, 0x0e, 0x2e, 0x29, 0xdf, 0x28, 0x8b, 0x65, 0xb3, 0x07,
            0x10, 0xdc, 0xbc, 0xd1,
        ],
        &[0, 0, 0, 0, 0, 0],
    ),
    (
        "s1-tuples-ternary-k1",
        [
            0xe0, 0xd7, 0x7e, 0x11, 0x0b, 0xed, 0x0b, 0x81, 0x94, 0x1d, 0x61, 0x26, 0x0c, 0x37,
            0x37, 0xfd, 0x41, 0xe7, 0xd2, 0x8e, 0xe3, 0xf9, 0x6b, 0x9a, 0x9b, 0x7e, 0x6a, 0xb2,
            0xf7, 0xa5, 0x9e, 0xfe,
        ],
        &[128, 0, -128, -127, 0, 127],
    ),
    (
        "s1-tuples-pentary-k1",
        [
            0xe6, 0xac, 0x75, 0x56, 0x8a, 0xf5, 0x55, 0xcf, 0xe8, 0x60, 0x66, 0xb8, 0x5a, 0xe0,
            0xfc, 0x0b, 0x64, 0xd6, 0x24, 0x76, 0x79, 0xef, 0x2b, 0x4c, 0xce, 0xe2, 0x68, 0xa2,
            0x0e, 0xa4, 0x1a, 0xe2,
        ],
        &[256, 128, 0, -128, -256, -254, -127, 0, 127, 254],
    ),
];

/// Fixed Stage 1 inline values and digest pins from the CPU-qualified matrix v1.
/// No caller-supplied values, large-output cases, or empty-output cases are accepted.
#[must_use]
pub fn guarded_inline_case(id: &str) -> Option<([u8; 32], &'static [i64])> {
    GUARDED_INLINE_CASES
        .iter()
        .find_map(|&(name, digest, values)| (name == id).then_some((digest, values)))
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
        if self.numerical() && self.expected_values(binding).is_none() {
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
