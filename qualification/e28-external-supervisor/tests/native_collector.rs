//! Ordered fixture source and real harmless worker integration; no host queries.
#![cfg(target_os = "linux")]
use computing_gpu_supervisor::native_collector::{NativeCollector, Query, Source};
use computing_gpu_supervisor::worker_ipc::IpcWorker;
use computing_gpu_supervisor::{supervise, MonoClock, Policy, Probe, ProbeError, Status, Wait};
use std::collections::VecDeque;
use std::process::Command;
use std::thread;
use std::time::{Duration, Instant};

const BOOT: &str = "0123456789abcdef0123456789abcdef";
const UUID: &[u8] = b"01234567-89ab-cdef-0123-456789abcdef\n";
const TEMP: &[u8] = b"0000:01:00.0, 7.5, 50\n";
fn row(cursor: &str, time: u64, message: &str) -> Vec<u8> {
    format!("__CURSOR={cursor}\n__MONOTONIC_TIMESTAMP={time}\n_BOOT_ID={BOOT}\n_TRANSPORT=kernel\nMESSAGE={message}\n\n").into_bytes()
}
fn boot() -> Query {
    Query::Boot
}
fn anchor() -> Query {
    Query::Anchor {
        boot: BOOT.to_owned(),
    }
}
fn delta(cursor: &str) -> Query {
    Query::Delta {
        boot: BOOT.to_owned(),
        cursor: cursor.to_owned(),
    }
}
type Step = (Query, Result<Vec<u8>, ProbeError>);
struct Fixture {
    steps: VecDeque<Step>,
    deadlines: Vec<Instant>,
}
impl Fixture {
    fn new(steps: Vec<Step>) -> Self {
        Self {
            steps: steps.into(),
            deadlines: Vec::new(),
        }
    }
}
impl Source for Fixture {
    fn query(&mut self, query: &Query, deadline: Instant) -> Result<Vec<u8>, ProbeError> {
        assert!(deadline > Instant::now());
        self.deadlines.push(deadline);
        let (expected, result) = self.steps.pop_front().expect("unexpected source query");
        assert_eq!(&expected, query);
        result
    }
}
fn step(q: Query, bytes: &[u8]) -> Step {
    (q, Ok(bytes.to_vec()))
}
fn first(bytes: &[u8]) -> Vec<Step> {
    vec![
        step(boot(), UUID),
        step(anchor(), bytes),
        step(boot(), UUID),
        step(Query::Thermal, TEMP),
        step(delta("s=first"), bytes),
        step(boot(), UUID),
    ]
}
fn later(cursor: &str, bytes: &[u8]) -> Vec<Step> {
    vec![
        step(boot(), UUID),
        step(Query::Thermal, TEMP),
        step(delta(cursor), bytes),
        step(boot(), UUID),
    ]
}
fn collector(steps: Vec<Step>) -> NativeCollector<Fixture> {
    NativeCollector::new(
        Fixture::new(steps),
        Instant::now() + Duration::from_secs(6),
        500,
    )
    .unwrap()
}
#[test]
fn ordered_observations_share_deadline_and_advance_cursor() {
    let a = row("s=first", 1, "initial");
    let b = row("s=next", 2, "new");
    let mut batch = a.clone();
    batch.extend(&b);
    let mut steps = first(&a);
    steps.extend(later("s=first", &batch));
    steps.extend(later("s=next", &b));
    let mut c = collector(steps);
    assert_eq!(c.boot_witness().unwrap().cursor, "s=first");
    c.thermal().unwrap();
    assert_eq!(c.journal_since().unwrap().lines, [] as [String; 0]);
    assert_eq!(c.boot_witness().unwrap().cursor, "s=first");
    c.thermal().unwrap();
    assert_eq!(c.journal_since().unwrap().lines, ["new"]);
    assert_eq!(c.boot_witness().unwrap().cursor, "s=next");
    c.thermal().unwrap();
    assert_eq!(c.journal_since().unwrap().lines, [] as [String; 0]);
    let f = c.into_source();
    assert_eq!(f.steps, VecDeque::<Step>::new());
    for group in [&f.deadlines[..6], &f.deadlines[6..10], &f.deadlines[10..]] {
        assert!(group.iter().all(|d| *d == group[0]));
    }
}
#[test]
fn reboot_and_missing_anchor_poison_session() {
    let a = row("s=first", 1, "initial");
    let mut steps = first(&a);
    steps[5].1 = Ok(b"aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa\n".to_vec());
    let mut c = collector(steps);
    c.boot_witness().unwrap();
    c.thermal().unwrap();
    assert_eq!(c.journal_since(), Err(ProbeError::JournalAccess));
    assert_eq!(c.boot_witness(), Err(ProbeError::Unavailable));
    let mut steps = first(&a);
    steps[4].1 = Ok(row("s=wrong", 2, "lost anchor"));
    let mut c = collector(steps);
    c.boot_witness().unwrap();
    c.thermal().unwrap();
    assert_eq!(c.journal_since(), Err(ProbeError::JournalAccess));
    assert_eq!(c.boot_witness(), Err(ProbeError::Unavailable));
}
#[test]
fn invalid_native_boot_and_out_of_order_never_query_further() {
    let mut c = collector(vec![step(boot(), b"0123456789abcdef0123456789abcdef\n")]);
    assert_eq!(c.boot_witness(), Err(ProbeError::JournalAccess));
    assert_eq!(c.boot_witness(), Err(ProbeError::Unavailable));
    assert_eq!(c.into_source().deadlines.len(), 1);
    let mut c = collector(Vec::new());
    assert_eq!(c.thermal(), Err(ProbeError::Unavailable));
    assert_eq!(c.boot_witness(), Err(ProbeError::Unavailable));
}
struct Clock(Instant);
impl MonoClock for Clock {
    fn now_ms(&self) -> u64 {
        u64::try_from(self.0.elapsed().as_millis()).unwrap_or(u64::MAX)
    }
    fn wait_until(&self, at_ms: u64) -> Wait {
        thread::sleep(Duration::from_millis(
            at_ms.saturating_sub(self.now_ms()).clamp(1, 5),
        ));
        Wait::Timeout
    }
}
fn supervise_fixture(
    steps: Vec<Step>,
    reserve: u64,
    sample: u64,
) -> (computing_gpu_supervisor::Report, Fixture) {
    let clock = Clock(Instant::now());
    let mut c = NativeCollector::new(
        Fixture::new(steps),
        clock.0 + Duration::from_secs(4),
        reserve,
    )
    .unwrap();
    let mut command = Command::new("/usr/bin/python3");
    command.args([
        "-I",
        "-B",
        concat!(env!("CARGO_MANIFEST_DIR"), "/tests/fixtures/worker.py"),
        "pass",
    ]);
    let mut worker = IpcWorker::new(command, clock.0 + Duration::from_secs(4));
    let mut policy = Policy::e28_host();
    policy.total_ms = 4000;
    policy.case_ms = 2000;
    policy.sample_ms = sample;
    let report = supervise(&policy, &mut c, &mut worker, &clock, true);
    (report, c.into_source())
}
#[test]
fn supervisor_and_native_collector_complete_real_harmless_handshake() {
    let a = row("s=first", 1, "initial");
    let mut steps = first(&a);
    steps.extend(later("s=first", &a));
    steps.extend(later("s=first", &a));
    let (report, f) = supervise_fixture(steps, 500, 3000);
    assert_eq!(report.status, Status::CandidateNumericalPassNotQualified);
    assert_eq!(report.worker_reaped, Some(true));
    assert!(!report.production_ready);
    assert_eq!(f.steps, VecDeque::<Step>::new());
}
#[test]
fn flagged_delta_blocks_worker_and_cleanup_error_requires_recovery() {
    let a = row("s=first", 1, "initial");
    let mut batch = a.clone();
    batch.extend(row("s=two", 2, "NVRM: Xid 79"));
    let mut steps = first(&a);
    steps[4].1 = Ok(batch);
    let (report, _) = supervise_fixture(steps, 500, 3000);
    assert_eq!(report.status, Status::HostKernelEventStop);
    assert!(!report.worker_started);
    let (report, _) = supervise_fixture(vec![(Query::Boot, Err(ProbeError::Cleanup))], 500, 3000);
    assert_eq!(report.status, Status::TelemetryCleanupUnverified);
    assert!(report.requires_owner_recovery);
    assert!(!report.worker_started);
}
#[test]
fn impossible_reserve_refuses_before_source() {
    let (report, f) = supervise_fixture(Vec::new(), 500, 500);
    assert_eq!(report.status, Status::TelemetryUnavailable);
    assert!(!report.worker_started);
    assert_eq!(f.deadlines, Vec::<Instant>::new());
}

struct LateSource {
    failure: bool,
}
impl Source for LateSource {
    fn query(&mut self, _: &Query, _: Instant) -> Result<Vec<u8>, ProbeError> {
        thread::sleep(Duration::from_millis(30));
        if self.failure {
            Err(ProbeError::Cleanup)
        } else {
            Ok(UUID.to_vec())
        }
    }
}
#[test]
fn late_source_cannot_become_success_and_cleanup_fault_survives() {
    for (failure, expected) in [
        (false, ProbeError::Unavailable),
        (true, ProbeError::Cleanup),
    ] {
        let mut c = NativeCollector::new(
            LateSource { failure },
            Instant::now() + Duration::from_secs(2),
            5,
        )
        .unwrap();
        assert_eq!(c.boot_witness(), Err(expected));
        assert_eq!(c.boot_witness(), Err(ProbeError::Unavailable));
    }
}
