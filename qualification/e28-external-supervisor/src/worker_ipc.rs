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
const FULL_LIMIT: usize = 22_016;
const FULL_MAX_VALUES: usize = 1280;
const FULL_SESSION: &str = "e28-gold-stage1-full-guarded-v1";
const STAGE2_INLINE_SESSION: &str = "e28-gold-stage2-inline-held-v1";
const STAGE2_FULL_SESSION: &str = "e28-gold-stage2-full-held-v1";
#[path = "stage2_expected.rs"]
mod stage2;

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
    ManagedGuardedFull,
    Stage2Inline,
    Stage2Full,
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

    /// Exact full-output fixture adapter; the larger cap applies only after GO.
    #[must_use]
    pub fn new_managed_guarded_full(command: Command, start_deadline: Instant) -> Self {
        let mut worker = Self::new_managed_fixture(command, start_deadline);
        worker.mode = Mode::ManagedGuardedFull;
        worker
    }

    /// Offline Stage2 fixture relay mode. Does not grant GPU authorization.
    #[must_use]
    pub fn new_stage2_fixture(command: Command, start_deadline: Instant, full: bool) -> Self {
        let mut worker = Self::new_managed_fixture(command, start_deadline);
        worker.mode = if full {
            Mode::Stage2Full
        } else {
            Mode::Stage2Inline
        };
        worker
    }

    fn full_output(&self) -> bool {
        matches!(self.mode, Mode::ManagedGuardedFull | Mode::Stage2Full)
    }

    fn guarded(&self) -> bool {
        matches!(
            self.mode,
            Mode::ManagedGuardedInline
                | Mode::ManagedGuardedFull
                | Mode::Stage2Inline
                | Mode::Stage2Full
        )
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
            Mode::ManagedGuardedFull => {
                if binding.session_id != FULL_SESSION
                    || binding.pci != "00000000:01:00.0"
                    || binding.launches != 1
                {
                    return None;
                }
                let (digest, values) = guarded_full_case(&binding.fixture_id)?;
                (binding.output_sha256 == digest).then(|| values.to_vec())
            }
            Mode::Stage2Inline | Mode::Stage2Full => {
                let full = self.full_output();
                let session = if full {
                    STAGE2_FULL_SESSION
                } else {
                    STAGE2_INLINE_SESSION
                };
                if binding.session_id != session
                    || binding.pci != "00000000:01:00.0"
                    || binding.launches != 1
                {
                    return None;
                }
                let (digest, values) = stage2_case(&binding.fixture_id, full)?;
                (binding.output_sha256 == digest).then(|| values.to_vec())
            }
            _ => None,
        }
    }

    fn numerical(&self) -> bool {
        matches!(
            self.mode,
            Mode::ManagedNumerical
                | Mode::ManagedGuardedInline
                | Mode::ManagedGuardedFull
                | Mode::Stage2Inline
                | Mode::Stage2Full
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
        let cap = if self.full_output() && self.phase == Phase::Result {
            FULL_LIMIT
        } else {
            LIMIT
        };
        let stream = self.stream.as_mut().ok_or(WorkerFault)?;
        let mut chunk = [0_u8; LIMIT + 1];
        // Each successful read increases the bounded buffer or observes EOF.
        // A continuously-writing peer can never monopolize the polling loop.
        while !self.eof {
            match stream.read(&mut chunk) {
                Ok(0) => self.eof = true,
                Ok(n) => {
                    if self.input.len() + n > cap {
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
            if self.full_output() {
                let Some(frame) = full_frame(&values) else {
                    return Some(self.invalid());
                };
                expected.push_str(&frame);
            } else {
                expected.push_str(&values_frame(&values));
            }
        }
        let values_end = expected.len();
        if self.guarded() {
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
            let frame = &self.input[result_len..values_end];
            let actual = if self.full_output() {
                decode_full(frame)
            } else {
                std::str::from_utf8(frame)
                    .ok()
                    .and_then(|line| line.strip_prefix("VALUES "))
                    .and_then(|line| line.strip_suffix('\n'))
                    .and_then(|line| {
                        line.split(' ')
                            .map(str::parse::<i64>)
                            .collect::<Result<Vec<_>, _>>()
                            .ok()
                    })
            };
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

const GUARDED_FULL_CASES: [InlineCase; 8] = [
    (
        "s1-k1-all-ternary",
        [
            0x68, 0x13, 0x98, 0x02, 0xef, 0x33, 0x90, 0x9f, 0x22, 0xed, 0x70, 0x82, 0xf0, 0x6c,
            0x83, 0x59, 0x66, 0x86, 0x83, 0xc1, 0xcb, 0x5a, 0x13, 0x26, 0x32, 0x70, 0x84, 0x37,
            0x92, 0x3f, 0x97, 0xf7,
        ],
        &[
            128, 0, -128, 127, 0, -127, 126, 0, -126, 125, 0, -125, 124, 0, -124, 123, 0, -123,
            122, 0, -122, 121, 0, -121, 120, 0, -120, 119, 0, -119, 118, 0, -118, 117, 0, -117,
            116, 0, -116, 115, 0, -115, 114, 0, -114, 113, 0, -113, 112, 0, -112, 111, 0, -111,
            110, 0, -110, 109, 0, -109, 108, 0, -108, 107, 0, -107, 106, 0, -106, 105, 0, -105,
            104, 0, -104, 103, 0, -103, 102, 0, -102, 101, 0, -101, 100, 0, -100, 99, 0, -99, 98,
            0, -98, 97, 0, -97, 96, 0, -96, 95, 0, -95, 94, 0, -94, 93, 0, -93, 92, 0, -92, 91, 0,
            -91, 90, 0, -90, 89, 0, -89, 88, 0, -88, 87, 0, -87, 86, 0, -86, 85, 0, -85, 84, 0,
            -84, 83, 0, -83, 82, 0, -82, 81, 0, -81, 80, 0, -80, 79, 0, -79, 78, 0, -78, 77, 0,
            -77, 76, 0, -76, 75, 0, -75, 74, 0, -74, 73, 0, -73, 72, 0, -72, 71, 0, -71, 70, 0,
            -70, 69, 0, -69, 68, 0, -68, 67, 0, -67, 66, 0, -66, 65, 0, -65, 64, 0, -64, 63, 0,
            -63, 62, 0, -62, 61, 0, -61, 60, 0, -60, 59, 0, -59, 58, 0, -58, 57, 0, -57, 56, 0,
            -56, 55, 0, -55, 54, 0, -54, 53, 0, -53, 52, 0, -52, 51, 0, -51, 50, 0, -50, 49, 0,
            -49, 48, 0, -48, 47, 0, -47, 46, 0, -46, 45, 0, -45, 44, 0, -44, 43, 0, -43, 42, 0,
            -42, 41, 0, -41, 40, 0, -40, 39, 0, -39, 38, 0, -38, 37, 0, -37, 36, 0, -36, 35, 0,
            -35, 34, 0, -34, 33, 0, -33, 32, 0, -32, 31, 0, -31, 30, 0, -30, 29, 0, -29, 28, 0,
            -28, 27, 0, -27, 26, 0, -26, 25, 0, -25, 24, 0, -24, 23, 0, -23, 22, 0, -22, 21, 0,
            -21, 20, 0, -20, 19, 0, -19, 18, 0, -18, 17, 0, -17, 16, 0, -16, 15, 0, -15, 14, 0,
            -14, 13, 0, -13, 12, 0, -12, 11, 0, -11, 10, 0, -10, 9, 0, -9, 8, 0, -8, 7, 0, -7, 6,
            0, -6, 5, 0, -5, 4, 0, -4, 3, 0, -3, 2, 0, -2, 1, 0, -1, 0, 0, 0, -1, 0, 1, -2, 0, 2,
            -3, 0, 3, -4, 0, 4, -5, 0, 5, -6, 0, 6, -7, 0, 7, -8, 0, 8, -9, 0, 9, -10, 0, 10, -11,
            0, 11, -12, 0, 12, -13, 0, 13, -14, 0, 14, -15, 0, 15, -16, 0, 16, -17, 0, 17, -18, 0,
            18, -19, 0, 19, -20, 0, 20, -21, 0, 21, -22, 0, 22, -23, 0, 23, -24, 0, 24, -25, 0, 25,
            -26, 0, 26, -27, 0, 27, -28, 0, 28, -29, 0, 29, -30, 0, 30, -31, 0, 31, -32, 0, 32,
            -33, 0, 33, -34, 0, 34, -35, 0, 35, -36, 0, 36, -37, 0, 37, -38, 0, 38, -39, 0, 39,
            -40, 0, 40, -41, 0, 41, -42, 0, 42, -43, 0, 43, -44, 0, 44, -45, 0, 45, -46, 0, 46,
            -47, 0, 47, -48, 0, 48, -49, 0, 49, -50, 0, 50, -51, 0, 51, -52, 0, 52, -53, 0, 53,
            -54, 0, 54, -55, 0, 55, -56, 0, 56, -57, 0, 57, -58, 0, 58, -59, 0, 59, -60, 0, 60,
            -61, 0, 61, -62, 0, 62, -63, 0, 63, -64, 0, 64, -65, 0, 65, -66, 0, 66, -67, 0, 67,
            -68, 0, 68, -69, 0, 69, -70, 0, 70, -71, 0, 71, -72, 0, 72, -73, 0, 73, -74, 0, 74,
            -75, 0, 75, -76, 0, 76, -77, 0, 77, -78, 0, 78, -79, 0, 79, -80, 0, 80, -81, 0, 81,
            -82, 0, 82, -83, 0, 83, -84, 0, 84, -85, 0, 85, -86, 0, 86, -87, 0, 87, -88, 0, 88,
            -89, 0, 89, -90, 0, 90, -91, 0, 91, -92, 0, 92, -93, 0, 93, -94, 0, 94, -95, 0, 95,
            -96, 0, 96, -97, 0, 97, -98, 0, 98, -99, 0, 99, -100, 0, 100, -101, 0, 101, -102, 0,
            102, -103, 0, 103, -104, 0, 104, -105, 0, 105, -106, 0, 106, -107, 0, 107, -108, 0,
            108, -109, 0, 109, -110, 0, 110, -111, 0, 111, -112, 0, 112, -113, 0, 113, -114, 0,
            114, -115, 0, 115, -116, 0, 116, -117, 0, 117, -118, 0, 118, -119, 0, 119, -120, 0,
            120, -121, 0, 121, -122, 0, 122, -123, 0, 123, -124, 0, 124, -125, 0, 125, -126, 0,
            126, -127, 0, 127,
        ],
    ),
    (
        "s1-exhaustive-codes-ternary",
        [
            0xe7, 0xe4, 0xff, 0x6c, 0x08, 0xe3, 0xb0, 0x6a, 0x23, 0x12, 0x16, 0x79, 0x45, 0x42,
            0x4e, 0x92, 0xc0, 0xe6, 0x8e, 0x03, 0x31, 0x23, 0xd0, 0xd5, 0x6b, 0xeb, 0x6f, 0x0a,
            0x98, 0x37, 0xc7, 0x81,
        ],
        &[
            -121, -40, 41, -94, -13, 68, -67, 14, 95, -112, -31, 50, -85, -4, 77, -58, 23, 104,
            -103, -22, 59, -76, 5, 86, -49, 32, 113, -118, -37, 44, -91, -10, 71, -64, 17, 98,
            -109, -28, 53, -82, -1, 80, -55, 26, 107, -100, -19, 62, -73, 8, 89, -46, 35, 116,
            -115, -34, 47, -88, -7, 74, -61, 20, 101, -106, -25, 56, -79, 2, 83, -52, 29, 110, -97,
            -16, 65, -70, 11, 92, -43, 38, 119, -120, -39, 42, -93, -12, 69, -66, 15, 96, -111,
            -30, 51, -84, -3, 78, -57, 24, 105, -102, -21, 60, -75, 6, 87, -48, 33, 114, -117, -36,
            45, -90, -9, 72, -63, 18, 99, -108, -27, 54, -81, 0, 81, -54, 27, 108, -99, -18, 63,
            -72, 9, 90, -45, 36, 117, -114, -33, 48, -87, -6, 75, -60, 21, 102, -105, -24, 57, -78,
            3, 84, -51, 30, 111, -96, -15, 66, -69, 12, 93, -42, 39, 120, -119, -38, 43, -92, -11,
            70, -65, 16, 97, -110, -29, 52, -83, -2, 79, -56, 25, 106, -101, -20, 61, -74, 7, 88,
            -47, 34, 115, -116, -35, 46, -89, -8, 73, -62, 19, 100, -107, -26, 55, -80, 1, 82, -53,
            28, 109, -98, -17, 64, -71, 10, 91, -44, 37, 118, -113, -32, 49, -86, -5, 76, -59, 22,
            103, -104, -23, 58, -77, 4, 85, -50, 31, 112, -95, -14, 67, -68, 13, 94, -41, 40, 121,
            -5, -4, -3, -4, -3, -2, -3, -2, -1, -4, -3, -2, -3, -2, -1, -2, -1, 0, -3, -2, -1, -2,
            -1, 0, -1, 0, 1, -4, -3, -2, -3, -2, -1, -2, -1, 0, -3, -2, -1, -2, -1, 0, -1, 0, 1,
            -2, -1, 0, -1, 0, 1, 0, 1, 2, -3, -2, -1, -2, -1, 0, -1, 0, 1, -2, -1, 0, -1, 0, 1, 0,
            1, 2, -1, 0, 1, 0, 1, 2, 1, 2, 3, -4, -3, -2, -3, -2, -1, -2, -1, 0, -3, -2, -1, -2,
            -1, 0, -1, 0, 1, -2, -1, 0, -1, 0, 1, 0, 1, 2, -3, -2, -1, -2, -1, 0, -1, 0, 1, -2, -1,
            0, -1, 0, 1, 0, 1, 2, -1, 0, 1, 0, 1, 2, 1, 2, 3, -2, -1, 0, -1, 0, 1, 0, 1, 2, -1, 0,
            1, 0, 1, 2, 1, 2, 3, 0, 1, 2, 1, 2, 3, 2, 3, 4, -3, -2, -1, -2, -1, 0, -1, 0, 1, -2,
            -1, 0, -1, 0, 1, 0, 1, 2, -1, 0, 1, 0, 1, 2, 1, 2, 3, -2, -1, 0, -1, 0, 1, 0, 1, 2, -1,
            0, 1, 0, 1, 2, 1, 2, 3, 0, 1, 2, 1, 2, 3, 2, 3, 4, -1, 0, 1, 0, 1, 2, 1, 2, 3, 0, 1, 2,
            1, 2, 3, 2, 3, 4, 1, 2, 3, 2, 3, 4, 3, 4, 5,
        ],
    ),
    (
        "s1-tuples-ternary-k2",
        [
            0xa3, 0xea, 0x16, 0x30, 0x3b, 0x8b, 0x13, 0x21, 0x3e, 0x85, 0x35, 0x0a, 0x22, 0xc8,
            0x1b, 0x11, 0x26, 0x90, 0x88, 0xde, 0x60, 0x65, 0xe7, 0xca, 0x03, 0x57, 0xc7, 0xa2,
            0x6e, 0xb7, 0x54, 0x8a,
        ],
        &[
            256, 128, 0, 128, 0, -128, 0, -128, -256, 1, -127, -255, 128, 0, -128, 255, 127, -1,
        ],
    ),
    (
        "s1-tuples-ternary-k3",
        [
            0xed, 0xfe, 0x81, 0x15, 0x82, 0x3d, 0xd2, 0xb7, 0x79, 0x2a, 0x1a, 0x18, 0xd2, 0x81,
            0x6e, 0xac, 0x14, 0xde, 0x5f, 0x9d, 0x0b, 0x06, 0xd0, 0x88, 0x04, 0xec, 0xd3, 0x24,
            0x4d, 0x82, 0xbb, 0x7b,
        ],
        &[
            384, 256, 128, 256, 128, 0, 128, 0, -128, 256, 128, 0, 128, 0, -128, 0, -128, -256,
            128, 0, -128, 0, -128, -256, -128, -256, -384, -126, 1, 128, -254, -127, 0, -382, -255,
            -128, 1, 128, 255, -127, 0, 127, -255, -128, -1, 128, 255, 382, 0, 127, 254, -128, -1,
            126,
        ],
    ),
    (
        "s1-k1-all-pentary",
        [
            0x62, 0xfb, 0xe4, 0x3e, 0x49, 0xb4, 0xd9, 0x3d, 0x16, 0x75, 0x53, 0xc6, 0x97, 0x16,
            0x20, 0x70, 0xa1, 0x24, 0x8c, 0xd3, 0x86, 0x8a, 0x61, 0xe7, 0xe7, 0x46, 0x67, 0x86,
            0xc6, 0x78, 0x45, 0x5e,
        ],
        &[
            256, 128, 0, -128, -256, 254, 127, 0, -127, -254, 252, 126, 0, -126, -252, 250, 125, 0,
            -125, -250, 248, 124, 0, -124, -248, 246, 123, 0, -123, -246, 244, 122, 0, -122, -244,
            242, 121, 0, -121, -242, 240, 120, 0, -120, -240, 238, 119, 0, -119, -238, 236, 118, 0,
            -118, -236, 234, 117, 0, -117, -234, 232, 116, 0, -116, -232, 230, 115, 0, -115, -230,
            228, 114, 0, -114, -228, 226, 113, 0, -113, -226, 224, 112, 0, -112, -224, 222, 111, 0,
            -111, -222, 220, 110, 0, -110, -220, 218, 109, 0, -109, -218, 216, 108, 0, -108, -216,
            214, 107, 0, -107, -214, 212, 106, 0, -106, -212, 210, 105, 0, -105, -210, 208, 104, 0,
            -104, -208, 206, 103, 0, -103, -206, 204, 102, 0, -102, -204, 202, 101, 0, -101, -202,
            200, 100, 0, -100, -200, 198, 99, 0, -99, -198, 196, 98, 0, -98, -196, 194, 97, 0, -97,
            -194, 192, 96, 0, -96, -192, 190, 95, 0, -95, -190, 188, 94, 0, -94, -188, 186, 93, 0,
            -93, -186, 184, 92, 0, -92, -184, 182, 91, 0, -91, -182, 180, 90, 0, -90, -180, 178,
            89, 0, -89, -178, 176, 88, 0, -88, -176, 174, 87, 0, -87, -174, 172, 86, 0, -86, -172,
            170, 85, 0, -85, -170, 168, 84, 0, -84, -168, 166, 83, 0, -83, -166, 164, 82, 0, -82,
            -164, 162, 81, 0, -81, -162, 160, 80, 0, -80, -160, 158, 79, 0, -79, -158, 156, 78, 0,
            -78, -156, 154, 77, 0, -77, -154, 152, 76, 0, -76, -152, 150, 75, 0, -75, -150, 148,
            74, 0, -74, -148, 146, 73, 0, -73, -146, 144, 72, 0, -72, -144, 142, 71, 0, -71, -142,
            140, 70, 0, -70, -140, 138, 69, 0, -69, -138, 136, 68, 0, -68, -136, 134, 67, 0, -67,
            -134, 132, 66, 0, -66, -132, 130, 65, 0, -65, -130, 128, 64, 0, -64, -128, 126, 63, 0,
            -63, -126, 124, 62, 0, -62, -124, 122, 61, 0, -61, -122, 120, 60, 0, -60, -120, 118,
            59, 0, -59, -118, 116, 58, 0, -58, -116, 114, 57, 0, -57, -114, 112, 56, 0, -56, -112,
            110, 55, 0, -55, -110, 108, 54, 0, -54, -108, 106, 53, 0, -53, -106, 104, 52, 0, -52,
            -104, 102, 51, 0, -51, -102, 100, 50, 0, -50, -100, 98, 49, 0, -49, -98, 96, 48, 0,
            -48, -96, 94, 47, 0, -47, -94, 92, 46, 0, -46, -92, 90, 45, 0, -45, -90, 88, 44, 0,
            -44, -88, 86, 43, 0, -43, -86, 84, 42, 0, -42, -84, 82, 41, 0, -41, -82, 80, 40, 0,
            -40, -80, 78, 39, 0, -39, -78, 76, 38, 0, -38, -76, 74, 37, 0, -37, -74, 72, 36, 0,
            -36, -72, 70, 35, 0, -35, -70, 68, 34, 0, -34, -68, 66, 33, 0, -33, -66, 64, 32, 0,
            -32, -64, 62, 31, 0, -31, -62, 60, 30, 0, -30, -60, 58, 29, 0, -29, -58, 56, 28, 0,
            -28, -56, 54, 27, 0, -27, -54, 52, 26, 0, -26, -52, 50, 25, 0, -25, -50, 48, 24, 0,
            -24, -48, 46, 23, 0, -23, -46, 44, 22, 0, -22, -44, 42, 21, 0, -21, -42, 40, 20, 0,
            -20, -40, 38, 19, 0, -19, -38, 36, 18, 0, -18, -36, 34, 17, 0, -17, -34, 32, 16, 0,
            -16, -32, 30, 15, 0, -15, -30, 28, 14, 0, -14, -28, 26, 13, 0, -13, -26, 24, 12, 0,
            -12, -24, 22, 11, 0, -11, -22, 20, 10, 0, -10, -20, 18, 9, 0, -9, -18, 16, 8, 0, -8,
            -16, 14, 7, 0, -7, -14, 12, 6, 0, -6, -12, 10, 5, 0, -5, -10, 8, 4, 0, -4, -8, 6, 3, 0,
            -3, -6, 4, 2, 0, -2, -4, 2, 1, 0, -1, -2, 0, 0, 0, 0, 0, -2, -1, 0, 1, 2, -4, -2, 0, 2,
            4, -6, -3, 0, 3, 6, -8, -4, 0, 4, 8, -10, -5, 0, 5, 10, -12, -6, 0, 6, 12, -14, -7, 0,
            7, 14, -16, -8, 0, 8, 16, -18, -9, 0, 9, 18, -20, -10, 0, 10, 20, -22, -11, 0, 11, 22,
            -24, -12, 0, 12, 24, -26, -13, 0, 13, 26, -28, -14, 0, 14, 28, -30, -15, 0, 15, 30,
            -32, -16, 0, 16, 32, -34, -17, 0, 17, 34, -36, -18, 0, 18, 36, -38, -19, 0, 19, 38,
            -40, -20, 0, 20, 40, -42, -21, 0, 21, 42, -44, -22, 0, 22, 44, -46, -23, 0, 23, 46,
            -48, -24, 0, 24, 48, -50, -25, 0, 25, 50, -52, -26, 0, 26, 52, -54, -27, 0, 27, 54,
            -56, -28, 0, 28, 56, -58, -29, 0, 29, 58, -60, -30, 0, 30, 60, -62, -31, 0, 31, 62,
            -64, -32, 0, 32, 64, -66, -33, 0, 33, 66, -68, -34, 0, 34, 68, -70, -35, 0, 35, 70,
            -72, -36, 0, 36, 72, -74, -37, 0, 37, 74, -76, -38, 0, 38, 76, -78, -39, 0, 39, 78,
            -80, -40, 0, 40, 80, -82, -41, 0, 41, 82, -84, -42, 0, 42, 84, -86, -43, 0, 43, 86,
            -88, -44, 0, 44, 88, -90, -45, 0, 45, 90, -92, -46, 0, 46, 92, -94, -47, 0, 47, 94,
            -96, -48, 0, 48, 96, -98, -49, 0, 49, 98, -100, -50, 0, 50, 100, -102, -51, 0, 51, 102,
            -104, -52, 0, 52, 104, -106, -53, 0, 53, 106, -108, -54, 0, 54, 108, -110, -55, 0, 55,
            110, -112, -56, 0, 56, 112, -114, -57, 0, 57, 114, -116, -58, 0, 58, 116, -118, -59, 0,
            59, 118, -120, -60, 0, 60, 120, -122, -61, 0, 61, 122, -124, -62, 0, 62, 124, -126,
            -63, 0, 63, 126, -128, -64, 0, 64, 128, -130, -65, 0, 65, 130, -132, -66, 0, 66, 132,
            -134, -67, 0, 67, 134, -136, -68, 0, 68, 136, -138, -69, 0, 69, 138, -140, -70, 0, 70,
            140, -142, -71, 0, 71, 142, -144, -72, 0, 72, 144, -146, -73, 0, 73, 146, -148, -74, 0,
            74, 148, -150, -75, 0, 75, 150, -152, -76, 0, 76, 152, -154, -77, 0, 77, 154, -156,
            -78, 0, 78, 156, -158, -79, 0, 79, 158, -160, -80, 0, 80, 160, -162, -81, 0, 81, 162,
            -164, -82, 0, 82, 164, -166, -83, 0, 83, 166, -168, -84, 0, 84, 168, -170, -85, 0, 85,
            170, -172, -86, 0, 86, 172, -174, -87, 0, 87, 174, -176, -88, 0, 88, 176, -178, -89, 0,
            89, 178, -180, -90, 0, 90, 180, -182, -91, 0, 91, 182, -184, -92, 0, 92, 184, -186,
            -93, 0, 93, 186, -188, -94, 0, 94, 188, -190, -95, 0, 95, 190, -192, -96, 0, 96, 192,
            -194, -97, 0, 97, 194, -196, -98, 0, 98, 196, -198, -99, 0, 99, 198, -200, -100, 0,
            100, 200, -202, -101, 0, 101, 202, -204, -102, 0, 102, 204, -206, -103, 0, 103, 206,
            -208, -104, 0, 104, 208, -210, -105, 0, 105, 210, -212, -106, 0, 106, 212, -214, -107,
            0, 107, 214, -216, -108, 0, 108, 216, -218, -109, 0, 109, 218, -220, -110, 0, 110, 220,
            -222, -111, 0, 111, 222, -224, -112, 0, 112, 224, -226, -113, 0, 113, 226, -228, -114,
            0, 114, 228, -230, -115, 0, 115, 230, -232, -116, 0, 116, 232, -234, -117, 0, 117, 234,
            -236, -118, 0, 118, 236, -238, -119, 0, 119, 238, -240, -120, 0, 120, 240, -242, -121,
            0, 121, 242, -244, -122, 0, 122, 244, -246, -123, 0, 123, 246, -248, -124, 0, 124, 248,
            -250, -125, 0, 125, 250, -252, -126, 0, 126, 252, -254, -127, 0, 127, 254,
        ],
    ),
    (
        "s1-exhaustive-codes-pentary",
        [
            0xd9, 0x46, 0x28, 0x00, 0x62, 0x2b, 0x86, 0xa9, 0xbd, 0xa3, 0xae, 0xd7, 0x72, 0x4b,
            0xc3, 0xf6, 0xd8, 0xfb, 0xfc, 0x42, 0xa8, 0x93, 0xc1, 0x45, 0x65, 0xe7, 0x7a, 0xc2,
            0x65, 0x68, 0xae, 0x18,
        ],
        &[
            -62, -37, -12, 13, 38, -57, -32, -7, 18, 43, -52, -27, -2, 23, 48, -47, -22, 3, 28, 53,
            -42, -17, 8, 33, 58, -61, -36, -11, 14, 39, -56, -31, -6, 19, 44, -51, -26, -1, 24, 49,
            -46, -21, 4, 29, 54, -41, -16, 9, 34, 59, -60, -35, -10, 15, 40, -55, -30, -5, 20, 45,
            -50, -25, 0, 25, 50, -45, -20, 5, 30, 55, -40, -15, 10, 35, 60, -59, -34, -9, 16, 41,
            -54, -29, -4, 21, 46, -49, -24, 1, 26, 51, -44, -19, 6, 31, 56, -39, -14, 11, 36, 61,
            -58, -33, -8, 17, 42, -53, -28, -3, 22, 47, -48, -23, 2, 27, 52, -43, -18, 7, 32, 57,
            -38, -13, 12, 37, 62, -6, -5, -4, -3, -2, -5, -4, -3, -2, -1, -4, -3, -2, -1, 0, -3,
            -2, -1, 0, 1, -2, -1, 0, 1, 2, -5, -4, -3, -2, -1, -4, -3, -2, -1, 0, -3, -2, -1, 0, 1,
            -2, -1, 0, 1, 2, -1, 0, 1, 2, 3, -4, -3, -2, -1, 0, -3, -2, -1, 0, 1, -2, -1, 0, 1, 2,
            -1, 0, 1, 2, 3, 0, 1, 2, 3, 4, -3, -2, -1, 0, 1, -2, -1, 0, 1, 2, -1, 0, 1, 2, 3, 0, 1,
            2, 3, 4, 1, 2, 3, 4, 5, -2, -1, 0, 1, 2, -1, 0, 1, 2, 3, 0, 1, 2, 3, 4, 1, 2, 3, 4, 5,
            2, 3, 4, 5, 6,
        ],
    ),
    (
        "s1-tuples-pentary-k2",
        [
            0xa0, 0x2b, 0x95, 0xa5, 0x56, 0x4d, 0xd0, 0x9c, 0xc5, 0x7a, 0x3c, 0x7d, 0x97, 0xed,
            0x49, 0x58, 0x44, 0x86, 0xe9, 0xbf, 0x8b, 0x66, 0xa1, 0x3e, 0xe3, 0x1d, 0x96, 0x0b,
            0xc5, 0xa1, 0xcc, 0x92,
        ],
        &[
            512, 384, 256, 128, 0, 384, 256, 128, 0, -128, 256, 128, 0, -128, -256, 128, 0, -128,
            -256, -384, 0, -128, -256, -384, -512, 2, -126, -254, -382, -510, 129, 1, -127, -255,
            -383, 256, 128, 0, -128, -256, 383, 255, 127, -1, -129, 510, 382, 254, 126, -2,
        ],
    ),
    (
        "s1-tuples-pentary-k3",
        [
            0x14, 0x3b, 0x59, 0xf2, 0xcb, 0x5a, 0x2c, 0x60, 0x97, 0x6a, 0xdb, 0x4a, 0x5f, 0xb2,
            0xe5, 0xb1, 0xd2, 0xc8, 0x82, 0x44, 0x41, 0xd7, 0x5b, 0x32, 0x47, 0xf5, 0x4c, 0xb4,
            0x0b, 0x33, 0x6c, 0x4f,
        ],
        &[
            768, 640, 512, 384, 256, 640, 512, 384, 256, 128, 512, 384, 256, 128, 0, 384, 256, 128,
            0, -128, 256, 128, 0, -128, -256, 640, 512, 384, 256, 128, 512, 384, 256, 128, 0, 384,
            256, 128, 0, -128, 256, 128, 0, -128, -256, 128, 0, -128, -256, -384, 512, 384, 256,
            128, 0, 384, 256, 128, 0, -128, 256, 128, 0, -128, -256, 128, 0, -128, -256, -384, 0,
            -128, -256, -384, -512, 384, 256, 128, 0, -128, 256, 128, 0, -128, -256, 128, 0, -128,
            -256, -384, 0, -128, -256, -384, -512, -128, -256, -384, -512, -640, 256, 128, 0, -128,
            -256, 128, 0, -128, -256, -384, 0, -128, -256, -384, -512, -128, -256, -384, -512,
            -640, -256, -384, -512, -640, -768, -252, -125, 2, 129, 256, -380, -253, -126, 1, 128,
            -508, -381, -254, -127, 0, -636, -509, -382, -255, -128, -764, -637, -510, -383, -256,
            -125, 2, 129, 256, 383, -253, -126, 1, 128, 255, -381, -254, -127, 0, 127, -509, -382,
            -255, -128, -1, -637, -510, -383, -256, -129, 2, 129, 256, 383, 510, -126, 1, 128, 255,
            382, -254, -127, 0, 127, 254, -382, -255, -128, -1, 126, -510, -383, -256, -129, -2,
            129, 256, 383, 510, 637, 1, 128, 255, 382, 509, -127, 0, 127, 254, 381, -255, -128, -1,
            126, 253, -383, -256, -129, -2, 125, 256, 383, 510, 637, 764, 128, 255, 382, 509, 636,
            0, 127, 254, 381, 508, -128, -1, 126, 253, 380, -256, -129, -2, 125, 252,
        ],
    ),
];

/// Exact exhaustive Stage 1 fixture output from independently qualified manifest.
#[must_use]
pub fn guarded_full_case(id: &str) -> Option<([u8; 32], &'static [i64])> {
    GUARDED_FULL_CASES
        .iter()
        .find_map(|&(name, digest, values)| (name == id).then_some((digest, values)))
}

/// Exact registered Stage2 oracle output; no arbitrary input or GPU access.
#[must_use]
pub fn stage2_case(id: &str, full: bool) -> Option<([u8; 32], &'static [i64])> {
    stage2::CASES
        .iter()
        .find(|(name, _, values)| *name == id && (values.len() > 16) == full)
        .map(|(_, digest, values)| (*digest, *values))
}

fn full_frame(values: &[i64]) -> Option<String> {
    if !(17..=FULL_MAX_VALUES).contains(&values.len()) {
        return None;
    }
    let mut frame = format!("DATA i64le {} ", values.len());
    for byte in values.iter().flat_map(|v| v.to_le_bytes()) {
        write!(frame, "{byte:02x}").ok()?;
    }
    frame.push('\n');
    Some(frame)
}

fn decode_full(frame: &[u8]) -> Option<Vec<i64>> {
    let line = std::str::from_utf8(frame).ok()?.strip_suffix('\n')?;
    let mut fields = line.split(' ');
    if fields.next()? != "DATA" || fields.next()? != "i64le" {
        return None;
    }
    let text_count = fields.next()?;
    let count = text_count.parse::<usize>().ok()?;
    if !(17..=FULL_MAX_VALUES).contains(&count) || count.to_string() != text_count {
        return None;
    }
    let hex = fields.next()?;
    if fields.next().is_some()
        || hex.len() != count * 16
        || !hex
            .bytes()
            .all(|v| v.is_ascii_digit() || (b'a'..=b'f').contains(&v))
    {
        return None;
    }
    let mut values = Vec::with_capacity(count);
    for start in (0..hex.len()).step_by(16) {
        let mut bytes = [0_u8; 8];
        for (i, byte) in bytes.iter_mut().enumerate() {
            *byte = u8::from_str_radix(&hex[start + i * 2..start + i * 2 + 2], 16).ok()?;
        }
        values.push(i64::from_le_bytes(bytes));
    }
    Some(values)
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

#[cfg(test)]
mod stage2_registration_tests {
    use super::*;
    #[test]
    fn all_stage2_bindings_are_exact_and_session_scoped() {
        let mut count = 0;
        for (id, digest, values) in &stage2::CASES {
            let full = values.len() > 16;
            let session = if full {
                STAGE2_FULL_SESSION
            } else {
                STAGE2_INLINE_SESSION
            };
            let mut binding = crate::Policy::e28_host().binding;
            binding.fixture_id = (*id).to_string();
            binding.session_id = session.to_string();
            binding.output_sha256 = *digest;
            binding.launches = 1;
            let worker =
                IpcWorker::new_stage2_fixture(Command::new("/bin/false"), Instant::now(), full);
            assert_eq!(worker.expected_values(&binding).as_deref(), Some(*values));
            binding.output_sha256 = [0; 32];
            assert!(worker.expected_values(&binding).is_none());
            binding.output_sha256 = *digest;
            binding.session_id = FULL_SESSION.to_string();
            assert!(worker.expected_values(&binding).is_none());
            assert!(stage2_case(id, !full).is_none());
            count += 1;
        }
        assert_eq!(count, 122);
    }
}
