//! External GPU safety supervisor for a future E28 worker process.
//!
//! This crate does not link CUDA and does not start `journalctl`, `nvidia-smi`,
//! or a worker while [`LIVE_SUPERVISION_ENABLED`] is false. The policy is
//! qualified with injected clocks, probes, and worker controls.
//!
//! A hard deadline is a monotonic budget enforced by the supervisor. It is
//! not a CUDA synchronize timeout. On expiry the supervisor asks the worker
//! to exit, waits, and kills it only if it is still alive. An unreaped
//! process is owner recovery. A stuck driver can outlive the client.
//! Thermal and kernel-journal probes run on a fixed cadence for the whole
//! session. A missed cadence, a failed probe, a missing boot witness, or a
//! flagged kernel line fails closed. There is no CPU fallback and no retry.
//!
//! The packed backend is not production-ready. This supervisor does not
//! authorize a live GPU run.

#![forbid(unsafe_code)]

mod policy;

pub mod process;

#[cfg(unix)]
pub mod capture;

pub mod journal;

#[cfg(unix)]
pub mod native_collector;
#[cfg(unix)]
pub mod thermal_stream;

#[cfg(unix)]
pub mod worker_ipc;

pub use policy::{
    supervise, BootWitness, JobBinding, JournalWindow, MonoClock, Policy, Probe, ProbeError,
    Report, Status, ThermalSample, Wait, Worker, WorkerFault, WorkerMessage, WorkerOutcome,
    WorkerReport,
};

/// Live host supervision is closed. A later owner GO has to change this constant.
pub const LIVE_SUPERVISION_ENABLED: bool = false;
/// This crate is not a production control plane.
pub const PRODUCTION_READY: bool = false;

/// Entry used by a future live binary.
///
/// # Errors
///
/// Returns [`Status::LiveSourceHold`] while [`LIVE_SUPERVISION_ENABLED`] is false.
/// The function does not construct host commands on that path.
#[must_use]
pub fn run_live() -> Report {
    const {
        assert!(!LIVE_SUPERVISION_ENABLED);
        assert!(!PRODUCTION_READY);
    }
    if LIVE_SUPERVISION_ENABLED {
        return policy::host_session_refused();
    }
    Report::hold()
}
