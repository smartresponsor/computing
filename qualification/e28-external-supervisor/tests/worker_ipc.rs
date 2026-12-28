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

fn managed_exercise(
    command: Command,
    native: bool,
) -> (computing_gpu_supervisor::Report, Option<i32>) {
    let mut policy = Policy::e28_host();
    policy.total_ms = if native { 20_000 } else { 3_000 };
    policy.case_ms = if native { 16_000 } else { 2_000 };
    // Synthetic probes only; real telemetry cadence is not qualified.
    policy.sample_ms = 30_000;
    policy.reap_grace_ms = 300;
    let clock = Clock(Instant::now());
    let mut worker =
        IpcWorker::new_managed_fixture(command, clock.0 + Duration::from_millis(policy.total_ms));
    let report = supervise(&policy, &mut SyntheticProbe, &mut worker, &clock, true);
    (report, worker.reaped_exit_code())
}

fn mock_relay(mode: &str) -> Command {
    let mut command = Command::new("/usr/bin/python3");
    command.args([
        "-I",
        "-B",
        concat!(
            env!("CARGO_MANIFEST_DIR"),
            "/tests/fixtures/managed_bridge.py"
        ),
        mode,
    ]);
    command
}

#[test]
fn managed_relay_needs_exact_containment_and_reaped_zero() {
    let (report, exit) = managed_exercise(mock_relay("pass"), false);
    assert_eq!(report.status, Status::CandidateNumericalPassNotQualified);
    assert_eq!(report.worker_reaped, Some(true));
    assert_eq!(exit, Some(0));
    assert!(!report.production_ready);
    for mode in ["missing", "wrong", "extra", "zero_inv", "relay_nonzero"] {
        let (report, exit) = managed_exercise(mock_relay(mode), false);
        assert_ne!(
            report.status,
            Status::CandidateNumericalPassNotQualified,
            "{mode}"
        );
        assert!(report.requires_owner_recovery, "{mode}");
        assert_eq!(report.worker_reaped, Some(false), "{mode}");
        assert_eq!(exit, None, "{mode}");
        assert!(!report.automatic_retry_allowed);
    }
}

#[test]
#[ignore = "owner-only synthetic native user-systemd fixtures; no GPU"]
fn native_managed_relay_acceptance() {
    let root = std::path::PathBuf::from(
        std::env::var_os("E28_MANAGED_FIXTURE_DIR").expect("owner staged fixture directory"),
    );
    assert!(root.is_absolute());
    for mode in ["pass", "nonzero", "early", "trailing", "stall_tree"] {
        let mut command = Command::new("/usr/bin/python3");
        command
            .args(["-I", "-B"])
            .arg(root.join("managed-worker-relay.py"))
            .args(["--mode", mode]);
        let (report, exit) = managed_exercise(command, true);
        if mode == "pass" {
            assert_eq!(report.status, Status::CandidateNumericalPassNotQualified);
            assert_eq!(report.worker_reaped, Some(true));
            assert_eq!(exit, Some(0));
        } else {
            assert_ne!(
                report.status,
                Status::CandidateNumericalPassNotQualified,
                "{mode}"
            );
            assert!(report.requires_owner_recovery, "{mode}");
            assert_eq!(exit, None, "{mode}");
            assert_eq!(report.worker_reaped, Some(false), "{mode}");
            if mode == "early" {
                assert!(!report.launch_permission_issued);
            }
        }
        assert!(!report.production_ready);
        assert!(!report.automatic_retry_allowed);
        println!("native managed relay {mode}: {:?}", report.status);
    }
}

#[test]
#[ignore = "owner-only exact statically held CUDA ELF in disposable user-systemd fixture"]
fn exact_held_cuda_worker_refuses_before_grant() {
    let root = std::path::PathBuf::from(
        std::env::var_os("E28_HELD_FIXTURE_DIR").expect("owner staged held artifact directory"),
    );
    assert!(root.is_absolute());
    let mut command = Command::new("/usr/bin/python3");
    command
        .args(["-I", "-B"])
        .arg(root.join("held-cuda-admission.py"))
        .arg("--relay");
    let (report, exit) = managed_exercise(command, true);
    assert_ne!(report.status, Status::CandidateNumericalPassNotQualified);
    assert!(!report.launch_permission_issued);
    assert!(report.requires_owner_recovery);
    assert_eq!(report.worker_reaped, Some(false));
    assert_eq!(exit, None);
    assert!(!report.production_ready);
    assert!(!report.automatic_retry_allowed);
    assert!(root.join("held-admission-receipt.json").is_file());
    println!("held CUDA worker: {:?}", report.status);
}

#[test]
fn managed_numerical_requires_actual_values_and_exact_binding() {
    for (fixture, digest, expected) in [
        (
            "e28-ternary-first",
            [
                0xc6, 0x84, 0xe8, 0x9b, 0x05, 0xe7, 0x00, 0x67, 0x41, 0x97, 0x8a, 0xaa, 0x98, 0x7b,
                0x4d, 0x88, 0xd0, 0x30, 0x2a, 0xdb, 0x6a, 0x1e, 0x21, 0x72, 0x6b, 0x11, 0x2e, 0xed,
                0x40, 0x13, 0x9e, 0xee,
            ],
            &[157_i64, 40][..],
        ),
        (
            "e28-pentary-extreme",
            [
                0x99, 0x18, 0x0b, 0xbe, 0x32, 0x68, 0x56, 0x2a, 0x38, 0x08, 0x38, 0xe8, 0x70, 0xa5,
                0x7c, 0x4a, 0x17, 0x51, 0x1d, 0xb7, 0xa1, 0xa5, 0xac, 0x9d, 0x37, 0xa1, 0x64, 0x73,
                0x5a, 0x03, 0xbb, 0x85,
            ],
            &[506_i64][..],
        ),
    ] {
        for mode in [
            "pass",
            "wrong",
            "missing",
            "extra",
            "noncanonical",
            "nonzero",
        ] {
            let mut command = Command::new("/usr/bin/python3");
            command.args([
                "-I",
                "-B",
                concat!(
                    env!("CARGO_MANIFEST_DIR"),
                    "/tests/fixtures/numerical_bridge.py"
                ),
                mode,
            ]);
            let clock = Clock(Instant::now());
            let mut p = Policy::e28_host();
            p.total_ms = 3000;
            p.case_ms = 2000;
            p.sample_ms = 5000;
            p.binding.fixture_id = fixture.to_owned();
            p.binding.output_sha256 = digest;
            p.binding.launches = 1;
            let mut worker =
                IpcWorker::new_managed_numerical_fixture(command, clock.0 + Duration::from_secs(3));
            let report = supervise(&p, &mut SyntheticProbe, &mut worker, &clock, true);
            if mode == "pass" {
                assert_eq!(report.status, Status::CandidateNumericalPassNotQualified);
                assert_eq!(worker.verified_values(), Some(expected));
                assert_eq!(worker.reaped_exit_code(), Some(0));
            } else {
                assert_ne!(report.status, Status::CandidateNumericalPassNotQualified);
                assert!(worker.verified_values().is_none());
            }
            assert!(!report.production_ready && !report.automatic_retry_allowed);
        }
    }
}

#[test]
fn guarded_inline_requires_exact_guard_and_fixture_binding() {
    use computing_gpu_supervisor::worker_ipc::guarded_inline_case;
    for fixture in [
        "e28-ternary-first",
        "e28-pentary-extreme",
        "g3-batched-ternary",
        "g4-pentary-partial-0",
        "g4-pentary-partial-1",
        "g5-ternary-positive",
        "g5-ternary-negative",
        "g5-pentary-negative",
        "g6-ternary-tail",
        "g7-pentary-tail",
        "g8-zero-k",
        "s1-tuples-ternary-k1",
        "s1-tuples-pentary-k1",
    ] {
        let (digest, values) = guarded_inline_case(fixture).unwrap();
        for mode in if fixture == "e28-ternary-first" {
            &[
                "pass",
                "guard_missing",
                "guard_zero",
                "guard_double",
                "guard_noncanonical",
                "wrong",
                "nonzero",
                "old_session",
                "wrong_digest",
            ][..]
        } else {
            &["pass"][..]
        } {
            let mut command = Command::new("/usr/bin/python3");
            command.args([
                "-I",
                "-B",
                concat!(
                    env!("CARGO_MANIFEST_DIR"),
                    "/tests/fixtures/numerical_bridge.py"
                ),
                mode,
            ]);
            let clock = Clock(Instant::now());
            let mut p = Policy::e28_host();
            p.total_ms = 3000;
            p.case_ms = 2000;
            p.sample_ms = 5000;
            p.binding.session_id = if *mode == "old_session" {
                "e28-gold-stage1-20261227"
            } else {
                "e28-gold-stage1-inline-guarded-v1"
            }
            .to_owned();
            p.binding.fixture_id = fixture.to_owned();
            p.binding.output_sha256 = if *mode == "wrong_digest" {
                [0; 32]
            } else {
                digest
            };
            p.binding.launches = 1;
            let mut worker =
                IpcWorker::new_managed_guarded_inline(command, clock.0 + Duration::from_secs(3));
            let report = supervise(&p, &mut SyntheticProbe, &mut worker, &clock, true);
            if *mode == "pass" {
                assert_eq!(
                    report.status,
                    Status::CandidateNumericalPassNotQualified,
                    "{fixture}"
                );
                assert_eq!(worker.verified_values(), Some(values));
                assert_eq!(worker.reaped_exit_code(), Some(0));
            } else {
                assert_ne!(
                    report.status,
                    Status::CandidateNumericalPassNotQualified,
                    "{mode}"
                );
                assert!(worker.verified_values().is_none());
            }
            assert!(!report.production_ready && !report.automatic_retry_allowed);
        }
    }
    for fixture in ["g8-zero-b", "g8-zero-m", "s1-k1-all-ternary", "unknown"] {
        assert!(guarded_inline_case(fixture).is_none());
    }
}

#[test]
fn full_output_requires_every_byte_and_bounded_transport() {
    use computing_gpu_supervisor::worker_ipc::guarded_full_case;
    for fixture in [
        "s1-k1-all-ternary",
        "s1-exhaustive-codes-ternary",
        "s1-tuples-ternary-k2",
        "s1-tuples-ternary-k3",
        "s1-k1-all-pentary",
        "s1-exhaustive-codes-pentary",
        "s1-tuples-pentary-k2",
        "s1-tuples-pentary-k3",
    ] {
        let (digest, values) = guarded_full_case(fixture).unwrap();
        for mode in if fixture == "s1-k1-all-pentary" {
            &[
                "pass",
                "byte",
                "uppercase",
                "truncated",
                "oversize",
                "wrong_count",
                "guard_missing",
                "nonzero",
                "old_session",
                "wrong_digest",
            ][..]
        } else {
            &["pass"][..]
        } {
            let mut command = Command::new("/usr/bin/python3");
            command.args([
                "-I",
                "-B",
                concat!(
                    env!("CARGO_MANIFEST_DIR"),
                    "/tests/fixtures/numerical_bridge.py"
                ),
                mode,
            ]);
            let clock = Clock(Instant::now());
            let mut p = Policy::e28_host();
            p.total_ms = 3000;
            p.case_ms = 2000;
            p.sample_ms = 5000;
            p.binding.session_id = if *mode == "old_session" {
                "e28-gold-stage1-inline-guarded-v1"
            } else {
                "e28-gold-stage1-full-guarded-v1"
            }
            .to_owned();
            p.binding.fixture_id = fixture.to_owned();
            p.binding.output_sha256 = if *mode == "wrong_digest" {
                [0; 32]
            } else {
                digest
            };
            p.binding.launches = 1;
            let mut worker =
                IpcWorker::new_managed_guarded_full(command, clock.0 + Duration::from_secs(3));
            let report = supervise(&p, &mut SyntheticProbe, &mut worker, &clock, true);
            if *mode == "pass" {
                assert_eq!(
                    report.status,
                    Status::CandidateNumericalPassNotQualified,
                    "{fixture}"
                );
                assert_eq!(worker.verified_values(), Some(values));
                assert_eq!(worker.reaped_exit_code(), Some(0));
            } else {
                assert_ne!(
                    report.status,
                    Status::CandidateNumericalPassNotQualified,
                    "{mode}"
                );
                assert!(worker.verified_values().is_none());
            }
            assert!(!report.production_ready && !report.automatic_retry_allowed);
        }
    }
    assert!(guarded_full_case("e28-ternary-first").is_none());
    assert!(guarded_full_case("g8-zero-b").is_none());
    assert!(guarded_full_case("unknown").is_none());
}

#[test]
fn stage2_managed_wire_pilots_and_wrong_output_fail_closed() {
    use computing_gpu_supervisor::worker_ipc::stage2_case;
    for (id, full) in [("s2-ternary-b1", false), ("s2-pentary-b33", true)] {
        let (digest, values) = stage2_case(id, full).unwrap();
        for mode in ["pass", "wrong", "guard_missing", "nonzero"] {
            let mut command = Command::new("/usr/bin/python3");
            command.args([
                "-I",
                "-B",
                concat!(
                    env!("CARGO_MANIFEST_DIR"),
                    "/tests/fixtures/numerical_bridge.py"
                ),
                mode,
            ]);
            let clock = Clock(Instant::now());
            let mut p = Policy::e28_host();
            p.total_ms = 3000;
            p.case_ms = 2000;
            p.sample_ms = 5000;
            p.binding.session_id = if full {
                "e28-gold-stage2-full-held-v1"
            } else {
                "e28-gold-stage2-inline-held-v1"
            }
            .to_owned();
            p.binding.fixture_id = id.to_owned();
            p.binding.output_sha256 = digest;
            p.binding.launches = 1;
            let mut worker =
                IpcWorker::new_stage2_fixture(command, clock.0 + Duration::from_secs(3), full);
            let report = supervise(&p, &mut SyntheticProbe, &mut worker, &clock, true);
            if mode == "pass" {
                assert_eq!(report.status, Status::CandidateNumericalPassNotQualified);
                assert_eq!(worker.verified_values(), Some(values));
            } else {
                assert_ne!(report.status, Status::CandidateNumericalPassNotQualified);
                assert!(worker.verified_values().is_none());
            }
            assert!(!report.production_ready && !report.automatic_retry_allowed);
        }
    }
}

#[test]
#[ignore = "Installed CPU-only capsule; synthetic telemetry; not GPU qualification"]
fn stage2_native_cpu_capsule_pilots() {
    use computing_gpu_supervisor::worker_ipc::stage2_case;
    for (id, full) in [("s2-ternary-b1", false), ("s2-pentary-b33", true)] {
        let (digest, values) = stage2_case(id, full).unwrap();
        let mut command = Command::new("/usr/bin/python3");
        command
            .args([
                "-I",
                "-B",
                concat!(
                    env!("CARGO_MANIFEST_DIR"),
                    "/tests/fixtures/e28-native-cpu/native-relay.py"
                ),
                if full {
                    "--full-relay"
                } else {
                    "--guarded-relay"
                },
            ])
            .env("E28_STAGE1_REHEARSAL", "cpu-only");
        let clock = Clock(Instant::now());
        let mut p = Policy::e28_host();
        p.total_ms = 10_000;
        p.case_ms = 8_000;
        p.sample_ms = 20_000;
        p.binding.session_id = if full {
            "e28-gold-stage2-full-held-v1"
        } else {
            "e28-gold-stage2-inline-held-v1"
        }
        .to_owned();
        p.binding.fixture_id = id.to_owned();
        p.binding.output_sha256 = digest;
        p.binding.launches = 1;
        let mut worker =
            IpcWorker::new_stage2_fixture(command, clock.0 + Duration::from_secs(10), full);
        let report = supervise(&p, &mut SyntheticProbe, &mut worker, &clock, true);
        assert_eq!(report.status, Status::CandidateNumericalPassNotQualified);
        assert_eq!(report.worker_reaped, Some(true));
        assert_eq!(worker.verified_values(), Some(values));
        assert!(!report.production_ready && !report.automatic_retry_allowed);
    }
    println!("E28_STAGE2_RUST_NATIVE_CPU_PILOTS_PASS_NO_GPU");
}
