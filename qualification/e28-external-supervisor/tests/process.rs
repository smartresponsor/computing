//! Real OS process fixtures; no shell, GPU, or host telemetry.

#![cfg(target_os = "linux")]

use computing_gpu_supervisor::process::{BoundedChild, WaitOutcome};
use std::io;
use std::process::Command;
use std::time::{Duration, Instant};

fn deadline() -> Instant {
    Instant::now() + Duration::from_secs(3)
}

#[test]
fn reaps_actual_zero_and_nonzero_status() {
    for (program, expected) in [("/usr/bin/true", 0), ("/usr/bin/false", 1)] {
        let limit = deadline();
        let mut child = BoundedChild::spawn(&mut Command::new(program), limit).unwrap();
        let WaitOutcome::Exited(status) = child.wait_until(limit).unwrap() else {
            panic!("ordinary fixture exceeded deadline");
        };
        assert_eq!(status.code(), Some(expected));
        assert_eq!(child.reaped_status(), Some(status));
        assert_eq!(
            child.kill_and_reap_until(deadline()).unwrap(),
            WaitOutcome::Exited(status)
        );
    }
}

#[test]
fn actual_running_child_deadline_is_not_success_and_reap_is_witnessed() {
    let mut command = Command::new("/usr/bin/sleep");
    command.arg("30");
    let mut child = BoundedChild::spawn(&mut command, deadline()).unwrap();
    let limit = Instant::now() + Duration::from_millis(80);
    assert_eq!(child.wait_until(limit).unwrap(), WaitOutcome::Deadline);
    assert!(child.reaped_status().is_none());
    let WaitOutcome::Exited(status) = child.kill_and_reap_until(deadline()).unwrap() else {
        panic!("child not reaped; owner recovery required");
    };
    assert!(!status.success());
    assert_eq!(child.reaped_status(), Some(status));
}

#[test]
fn expired_wait_never_reclassifies_cached_success() {
    let limit = deadline();
    let mut child = BoundedChild::spawn(&mut Command::new("/usr/bin/true"), limit).unwrap();
    assert!(matches!(child.wait_until(limit).unwrap(), WaitOutcome::Exited(s) if s.success()));
    assert_eq!(
        child.wait_until(Instant::now()).unwrap(),
        WaitOutcome::Deadline
    );
    assert!(child.reaped_status().is_some_and(|status| status.success()));
}

#[test]
fn failed_start_is_explicit_and_expired_start_is_not_attempted() {
    for (program, limit, kind) in [
        ("/usr/bin/true", Instant::now(), io::ErrorKind::TimedOut),
        ("true", deadline(), io::ErrorKind::InvalidInput),
        (
            "/no-such-e28-fixture-20261226",
            deadline(),
            io::ErrorKind::NotFound,
        ),
    ] {
        match BoundedChild::spawn(&mut Command::new(program), limit) {
            Err(error) => assert_eq!(error.kind(), kind),
            Ok(mut child) => {
                let _ = child.kill_and_reap_until(deadline());
                panic!("unexpected spawn");
            }
        }
    }
}
