//! Bounded OS-owned direct-child lifecycle for future supervisor adapters.
//!
//! This primitive is deliberately independent of CUDA, telemetry and worker
//! protocol. It launches only a trusted caller's direct executable, with all
//! standard streams closed to avoid pipe backpressure. It is not an admission
//! grant and does not implement process-tree containment or graceful IPC.
//! OS `spawn/kill/try_wait` calls are synchronous; uninterruptible kernel waits
//! are not covered. An unreaped child is an explicit recovery condition.

use std::io;
use std::process::{Child, Command, ExitStatus, Stdio};
use std::thread;
use std::time::{Duration, Instant};

const POLL_INTERVAL: Duration = Duration::from_millis(5);

/// A wait must distinguish a reaped exit from an exhausted deadline.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum WaitOutcome {
    /// Exact direct-child exit status, observed within budget.
    Exited(ExitStatus),
    /// Deadline reached; never promotes even a late zero exit to success.
    Deadline,
}

/// A direct child and its cached OS exit witness.
///
/// Retain the handle until reaped. On errors or a deadline, invoke the
/// explicit cleanup method and inspect the result. Dropping is only a
/// best-effort backstop, not a cleanup receipt.
#[must_use]
pub struct BoundedChild {
    child: Child,
    exit: Option<ExitStatus>,
}

impl BoundedChild {
    /// Spawn an explicitly trusted direct program, never a shell command
    /// assembled from request data. The caller supplies its absolute path.
    ///
    /// # Errors
    ///
    /// Returns an error for an expired pre-spawn deadline, a relative program
    /// path or an OS spawn failure. Spawn itself is not interruptible. A late
    /// spawn still returns the handle so cleanup cannot lose ownership.
    pub fn spawn(command: &mut Command, deadline: Instant) -> io::Result<Self> {
        command
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        Self::spawn_configured(command, deadline)
    }

    pub(crate) fn spawn_configured(command: &mut Command, deadline: Instant) -> io::Result<Self> {
        if Instant::now() >= deadline {
            return Err(io::Error::new(
                io::ErrorKind::TimedOut,
                "pre-spawn deadline",
            ));
        }
        if !std::path::Path::new(command.get_program()).is_absolute() {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "absolute trusted executable required",
            ));
        }
        let child = command.spawn()?;
        Ok(Self { child, exit: None })
    }

    /// Cached, reaped OS status; an absent status is never success.
    #[must_use]
    pub fn reaped_status(&self) -> Option<ExitStatus> {
        self.exit
    }

    pub(crate) fn sample_exit(&mut self) -> io::Result<Option<ExitStatus>> {
        if self.exit.is_none() {
            self.exit = self.child.try_wait()?;
        }
        Ok(self.exit)
    }

    /// Poll the exact direct child to an absolute monotonic deadline.
    ///
    /// # Errors
    ///
    /// Returns any OS polling error. The caller retains the child for recovery.
    pub fn wait_until(&mut self, deadline: Instant) -> io::Result<WaitOutcome> {
        loop {
            if Instant::now() >= deadline {
                return Ok(WaitOutcome::Deadline);
            }
            let status = self.sample_exit()?;
            let now = Instant::now();
            if now >= deadline {
                return Ok(WaitOutcome::Deadline);
            }
            if let Some(exit) = status {
                return Ok(WaitOutcome::Exited(exit));
            }
            thread::sleep(POLL_INTERVAL.min(deadline.saturating_duration_since(now)));
        }
    }

    /// Force-stop only the owned direct child if still running, and try to
    /// reap until the distinct cleanup deadline. No process search or retry.
    ///
    /// # Errors
    ///
    /// Returns an OS error if the child cannot be inspected or killed. An
    /// unobserved exit or cleanup deadline must be escalated, not treated
    /// as a successful teardown. The handle remains owned by the caller.
    pub fn kill_and_reap_until(&mut self, deadline: Instant) -> io::Result<WaitOutcome> {
        if let Some(status) = self.sample_exit()? {
            return Ok(if Instant::now() < deadline {
                WaitOutcome::Exited(status)
            } else {
                WaitOutcome::Deadline
            });
        }
        if let Err(error) = self.child.kill() {
            // Race: the exact child may have exited between poll and kill.
            if self.sample_exit()?.is_none() {
                return Err(error);
            }
        }
        self.wait_until(deadline)
    }
}

impl Drop for BoundedChild {
    fn drop(&mut self) {
        if self.exit.is_none() && matches!(self.sample_exit(), Ok(None)) {
            let _ = self.child.kill();
            let _ = self.sample_exit();
        }
    }
}
