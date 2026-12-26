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
        let expected = format!("RESULT {} PASS 0 0\n", self.job);
        if self.input.len() > expected.len() || !expected.as_bytes().starts_with(&self.input) {
            return Some(self.invalid());
        }
        if !self.eof {
            return None;
        }
        if self.input != expected.as_bytes() {
            return Some(self.invalid());
        }
        // Defer the result until exact child reaping; no synthetic exit code.
        if self.is_alive() {
            return None;
        }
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
