//! Bounded command capture for trusted direct telemetry executables.
//! No host command is selected here. Fixtures are harmless child processes.
use crate::process::{BoundedChild, WaitOutcome};
use std::io::{self, Read};
use std::os::fd::OwnedFd;
use std::os::unix::net::UnixStream;
use std::process::{Command, Stdio};
use std::thread;
use std::time::{Duration, Instant};

const OUT_CAP: usize = 262_144;
const ERR_CAP: usize = 8_192;

/// A failed capture must never be treated as an empty successful observation.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CaptureFault {
    /// Socket setup or direct child spawn failed.
    Start,
    /// Monotonic deadline expired.
    Deadline,
    /// Output reached the fixed capture limit.
    Limit,
    /// Stream or wait failed.
    Io,
    /// Child failed or emitted stderr.
    Unclean,
    /// Reaping could not be independently witnessed within cleanup budget.
    Unreaped,
}

fn pair() -> io::Result<(UnixStream, Stdio)> {
    let (reader, writer) = UnixStream::pair()?;
    reader.set_nonblocking(true)?;
    let fd: OwnedFd = writer.into();
    Ok((reader, Stdio::from(fd)))
}

fn drain(
    stream: &mut UnixStream,
    output: &mut Vec<u8>,
    cap: usize,
    deadline: Instant,
) -> Result<bool, CaptureFault> {
    let mut chunk = [0_u8; 4096];
    loop {
        if Instant::now() >= deadline {
            return Err(CaptureFault::Deadline);
        }
        match stream.read(&mut chunk) {
            Ok(0) => return Ok(true),
            Ok(n) => {
                if output.len() + n >= cap {
                    return Err(CaptureFault::Limit);
                }
                output.extend_from_slice(&chunk[..n]);
            }
            Err(e) if e.kind() == io::ErrorKind::WouldBlock => return Ok(false),
            Err(_) => return Err(CaptureFault::Io),
        }
    }
}

fn collect(
    child: &mut BoundedChild,
    out: &mut UnixStream,
    err: &mut UnixStream,
    deadline: Instant,
) -> Result<Vec<u8>, CaptureFault> {
    let (mut stdout, mut stderr) = (Vec::new(), Vec::new());
    let (mut out_eof, mut err_eof) = (false, false);
    loop {
        if Instant::now() >= deadline {
            return Err(CaptureFault::Deadline);
        }
        if !out_eof {
            out_eof = drain(out, &mut stdout, OUT_CAP, deadline)?;
        }
        if !err_eof {
            err_eof = drain(err, &mut stderr, ERR_CAP, deadline)?;
        }
        let exit = child.sample_exit().map_err(|_| CaptureFault::Io)?;
        if Instant::now() >= deadline {
            return Err(CaptureFault::Deadline);
        }
        if let Some(status) = exit {
            if !status.success() || !stderr.is_empty() {
                return Err(CaptureFault::Unclean);
            }
            if out_eof && err_eof {
                return Ok(stdout);
            }
        }
        thread::sleep(
            Duration::from_millis(2).min(deadline.saturating_duration_since(Instant::now())),
        );
    }
}

/// Capture only an explicitly trusted absolute direct executable. Both streams
/// must reach EOF, stderr must be empty and the exact child must be reaped
/// with exit zero before the deadline. Caller must ensure no shell or descendants.
/// # Errors
/// Returns a typed capture fault; a cleanup failure supersedes other faults.
/// Synchronous OS calls are not interruptible; this is not a hard watchdog.
pub fn capture(
    mut command: Command,
    deadline: Instant,
    cleanup_budget: Duration,
) -> Result<Vec<u8>, CaptureFault> {
    if Instant::now() >= deadline {
        return Err(CaptureFault::Deadline);
    }
    let (mut out, out_stdio) = pair().map_err(|_| CaptureFault::Start)?;
    let (mut err, err_stdio) = pair().map_err(|_| CaptureFault::Start)?;
    command
        .stdin(Stdio::null())
        .stdout(out_stdio)
        .stderr(err_stdio);
    let mut child =
        BoundedChild::spawn_configured(&mut command, deadline).map_err(|_| CaptureFault::Start)?;
    drop(command);
    let result = collect(&mut child, &mut out, &mut err, deadline);
    if result.is_err() && child.reaped_status().is_none() {
        let now = Instant::now();
        let cleanup = now.checked_add(cleanup_budget).unwrap_or(now);
        if !matches!(
            child.kill_and_reap_until(cleanup),
            Ok(WaitOutcome::Exited(_))
        ) {
            return Err(CaptureFault::Unreaped);
        }
    }
    result
}
