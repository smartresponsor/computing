//! Real direct-child IPC exercised with synthetic probes, no CUDA.

#![cfg(target_os = "linux")]

use computing_gpu_supervisor::worker_ipc::IpcWorker;
use computing_gpu_supervisor::{
    supervise, BootWitness, JournalWindow, MonoClock, Policy, Probe, ProbeError, Status,
    ThermalSample, Wait, Worker,
};
use std::process::Command;
use std::thread;
use std::time::{Duration, Instant};

struct Clock(Instant);

impl MonoClock for Clock {
    fn now_ms(&self) -> u64 {
        u64::try_from(self.0.elapsed().as_millis()).unwrap_or(u64::MAX)
    }

    fn wait_until(&self, at_ms: u64) -> Wait {
        let remaining = at_ms.saturating_sub(self.now_ms());
        thread::sleep(Duration::from_millis(remaining.clamp(1, 5)));
        Wait::Timeout
    }
}

struct SyntheticProbe;

impl Probe for SyntheticProbe {
    fn boot_witness(&mut self) -> Result<BootWitness, ProbeError> {
        Ok(BootWitness {
            boot_id: "0123456789abcdef0123456789abcdef".to_owned(),
            transport: "kernel".to_owned(),
            cursor: "synthetic-fixture".to_owned(),
            native_boot_id: "0123456789abcdef0123456789abcdef".to_owned(),
        })
    }

    fn thermal(&mut self) -> Result<ThermalSample, ProbeError> {
        Ok(ThermalSample {
            pci: "00000000:01:00.0".to_owned(),
            compute_cap: "7.5".to_owned(),
            temp_c: 50.0,
        })
    }

    fn journal_since(&mut self) -> Result<JournalWindow, ProbeError> {
        Ok(JournalWindow { lines: Vec::new() })
    }
}

fn exercise(mode: &str) -> (computing_gpu_supervisor::Report, Option<i32>) {
    let mut command = Command::new("/usr/bin/python3");
    command.args([
        "-I",
        "-B",
        concat!(env!("CARGO_MANIFEST_DIR"), "/tests/fixtures/worker.py"),
        mode,
    ]);
    let mut policy = Policy::e28_host();
    policy.total_ms = 3_000;
    policy.case_ms = if mode == "stall" { 150 } else { 2_000 };
    // Synthetic probe, so the normal live cadence is not being qualified.
    policy.sample_ms = 5_000;
    policy.reap_grace_ms = 100;
    let clock = Clock(Instant::now());
    let mut worker = IpcWorker::new(command, clock.0 + Duration::from_secs(3));
    let report = supervise(&policy, &mut SyntheticProbe, &mut worker, &clock, true);
    (report, worker.reaped_exit_code())
}

#[test]
fn real_handshake_receipt_and_zero_exit() {
    let (report, exit) = exercise("pass");
    assert_eq!(report.status, Status::CandidateNumericalPassNotQualified);
    assert_eq!(exit, Some(0));
    assert_eq!(report.worker_reaped, Some(true));
    assert!(!report.production_ready);
}

#[test]
fn malformed_early_or_oversize_frames_fail_closed() {
    for mode in ["early", "oversize", "mismatch", "trailing"] {
        let (report, _) = exercise(mode);
        assert_ne!(
            report.status,
            Status::CandidateNumericalPassNotQualified,
            "{mode}"
        );
        assert!(report.requires_owner_recovery);
        if matches!(mode, "early" | "oversize") {
            assert!(!report.launch_permission_issued);
        }
        assert_eq!(report.worker_reaped, Some(true));
    }
}

#[test]
fn valid_receipt_cannot_hide_nonzero_exit() {
    let (report, exit) = exercise("nonzero");
    assert_eq!(report.status, Status::WorkerExitUnverified);
    assert_eq!(exit, Some(7));
    assert_eq!(report.worker_reaped, Some(true));
}

#[test]
fn stalled_actual_worker_is_stopped_and_reaped() {
    let (report, exit) = exercise("stall");
    assert_eq!(report.status, Status::SupervisorDeadline);
    assert_eq!(report.worker_reaped, Some(true));
    assert!(exit.is_some_and(|code| code != 0));
    assert!(report.requires_owner_recovery);
    assert!(!report.automatic_retry_allowed);
}
