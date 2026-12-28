//! Offline supervisor policy. No host commands and no GPU.

use std::cell::{Cell, RefCell};
use std::rc::Rc;

use computing_gpu_supervisor::{
    run_live, supervise, BootWitness, JobBinding, JournalWindow, MonoClock, Policy, Probe,
    ProbeError, Status, ThermalSample, Wait, Worker, WorkerFault, WorkerMessage, WorkerOutcome,
    WorkerReport, LIVE_SUPERVISION_ENABLED, PRODUCTION_READY,
};

fn witness() -> BootWitness {
    BootWitness {
        boot_id: "0123456789abcdef0123456789abcdef".to_owned(),
        transport: "kernel".to_owned(),
        cursor: "cursor-1".to_owned(),
        native_boot_id: "0123456789abcdef0123456789abcdef".to_owned(),
    }
}

fn cool(temp: f64) -> ThermalSample {
    ThermalSample {
        pci: "00000000:01:00.0".to_owned(),
        compute_cap: "7.5".to_owned(),
        temp_c: temp,
    }
}

fn pass_report() -> WorkerReport {
    WorkerReport {
        binding: Policy::e28_host().binding,
        outcome: WorkerOutcome::Pass,
        cleanup_errors: Vec::new(),
        live_bytes_after_close: 0,
    }
}

struct ScriptClock {
    now: Rc<Cell<u64>>,
    jump: Cell<Option<u64>>,
    stall: Cell<bool>,
    immediate_message: Cell<bool>,
}

impl ScriptClock {
    fn new() -> Self {
        Self {
            now: Rc::new(Cell::new(0)),
            jump: Cell::new(None),
            stall: Cell::new(false),
            immediate_message: Cell::new(false),
        }
    }
}

impl MonoClock for ScriptClock {
    fn now_ms(&self) -> u64 {
        self.now.get()
    }

    fn wait_until(&self, at_ms: u64) -> Wait {
        if self.immediate_message.replace(false) {
            return Wait::Message;
        }
        if self.stall.get() {
            return Wait::Timeout;
        }
        let target = self.jump.take().unwrap_or(at_ms);
        self.now.set(target);
        Wait::Timeout
    }
}

struct FakeProbe {
    witness: Result<BootWitness, ProbeError>,
    thermal: Result<ThermalSample, ProbeError>,
    journal: JournalWindow,
    calls: RefCell<Vec<&'static str>>,
}

impl FakeProbe {
    fn healthy() -> Self {
        Self {
            witness: Ok(witness()),
            thermal: Ok(cool(50.0)),
            journal: JournalWindow { lines: Vec::new() },
            calls: RefCell::new(Vec::new()),
        }
    }
}

impl Probe for FakeProbe {
    fn boot_witness(&mut self) -> Result<BootWitness, ProbeError> {
        self.calls.borrow_mut().push("witness");
        self.witness.clone()
    }

    fn thermal(&mut self) -> Result<ThermalSample, ProbeError> {
        self.calls.borrow_mut().push("thermal");
        self.thermal.clone()
    }

    fn journal_since(&mut self) -> Result<JournalWindow, ProbeError> {
        self.calls.borrow_mut().push("journal");
        Ok(self.journal.clone())
    }
}

struct FakeWorker {
    alive: Cell<bool>,
    clock_now: Rc<Cell<u64>>,
    ready_at: Cell<Option<u64>>,
    finish_at: Cell<Option<u64>>,
    finish: RefCell<WorkerReport>,
    phase: Cell<u8>,
    stubborn: Cell<bool>,
    exit_code: Cell<Option<i32>>,
    finish_exit: Cell<Option<i32>>,
    start_fault: Cell<bool>,
    grant_delay: Cell<u64>,
    ready_delay_poll: Cell<bool>,
    log: RefCell<Vec<&'static str>>,
}

impl FakeWorker {
    fn silent() -> Self {
        Self {
            alive: Cell::new(false),
            clock_now: Rc::new(Cell::new(0)),
            ready_at: Cell::new(None),
            finish_at: Cell::new(None),
            finish: RefCell::new(pass_report()),
            phase: Cell::new(0),
            stubborn: Cell::new(false),
            exit_code: Cell::new(None),
            finish_exit: Cell::new(Some(0)),
            start_fault: Cell::new(false),
            grant_delay: Cell::new(0),
            ready_delay_poll: Cell::new(false),
            log: RefCell::new(Vec::new()),
        }
    }

    fn timed(clock: &ScriptClock, ready_at: u64, finish_at: u64, report: WorkerReport) -> Self {
        let mut worker = Self::silent();
        worker.clock_now = Rc::clone(&clock.now);
        worker.ready_at.set(Some(ready_at));
        worker.finish_at.set(Some(finish_at));
        *worker.finish.borrow_mut() = report;
        worker
    }
}

impl Worker for FakeWorker {
    fn start(&mut self, binding: &JobBinding) -> Result<(), WorkerFault> {
        assert_eq!(binding, &Policy::e28_host().binding);
        self.log.borrow_mut().push("start");
        self.alive.set(true);
        if self.start_fault.get() {
            Err(WorkerFault)
        } else {
            Ok(())
        }
    }

    fn poll(&mut self) -> Option<WorkerMessage> {
        let now = self.clock_now.get();
        if self.phase.get() == 0 && self.ready_at.get().is_some_and(|at| now >= at) {
            if self.ready_delay_poll.replace(false) {
                return None;
            }
            self.phase.set(1);
            return Some(WorkerMessage::Ready);
        }
        if self.phase.get() == 1 && self.finish_at.get().is_some_and(|at| now >= at) {
            self.phase.set(2);
            self.alive.set(false);
            self.exit_code.set(self.finish_exit.get());
            return Some(WorkerMessage::Finished(self.finish.borrow().clone()));
        }
        None
    }

    fn allow_launch(&mut self) -> Result<(), WorkerFault> {
        self.log.borrow_mut().push("launch");
        self.clock_now
            .set(self.clock_now.get().saturating_add(self.grant_delay.get()));
        Ok(())
    }

    fn is_alive(&self) -> bool {
        self.alive.get()
    }

    fn reaped_exit_code(&self) -> Option<i32> {
        self.exit_code.get()
    }

    fn terminate(&mut self) {
        self.log.borrow_mut().push("terminate");
        if !self.stubborn.get() {
            self.alive.set(false);
            self.exit_code.set(Some(1));
        }
    }

    fn kill(&mut self) {
        self.log.borrow_mut().push("kill");
        if !self.stubborn.get() {
            self.alive.set(false);
            self.exit_code.set(Some(1));
        }
    }

    fn join_ms(&mut self, _grace_ms: u64) {
        self.log.borrow_mut().push("join");
    }
}

#[test]
fn live_entry_stays_held() {
    const {
        assert!(!LIVE_SUPERVISION_ENABLED);
        assert!(!PRODUCTION_READY);
    }
    let report = run_live();
    assert_eq!(report.status, Status::LiveSourceHold);
    assert!(!report.worker_started);
    assert!(!report.journal_witness);
    assert!(!report.production_ready);
    assert!(!report.automatic_retry_allowed);
}

#[test]
fn hold_does_not_touch_probes_or_the_worker() {
    let mut probe = FakeProbe::healthy();
    let mut worker = FakeWorker::silent();
    let clock = ScriptClock::new();
    let report = supervise(&Policy::e28_host(), &mut probe, &mut worker, &clock, false);
    assert_eq!(report.status, Status::LiveSourceHold);
    assert!(probe.calls.borrow().is_empty());
    assert!(worker.log.borrow().is_empty());
}

#[test]
fn empty_boot_witness_fails_closed_before_the_worker() {
    let mut probe = FakeProbe::healthy();
    probe.witness.as_mut().unwrap().cursor.clear();
    let mut worker = FakeWorker::silent();
    let clock = ScriptClock::new();
    let report = supervise(&Policy::e28_host(), &mut probe, &mut worker, &clock, true);
    assert_eq!(report.status, Status::KernelJournalAccessUnverified);
    assert!(!report.worker_started);
    assert!(!probe.calls.borrow().contains(&"thermal"));
}

#[test]
fn missing_journal_command_fails_closed() {
    let mut probe = FakeProbe::healthy();
    probe.witness = Err(ProbeError::JournalAccess);
    let mut worker = FakeWorker::silent();
    let clock = ScriptClock::new();
    let report = supervise(&Policy::e28_host(), &mut probe, &mut worker, &clock, true);
    assert_eq!(report.status, Status::KernelJournalAccessUnverified);
    assert!(!report.worker_started);
}

#[test]
fn thermal_limit_and_rise_stop_before_launch() {
    let mut probe = FakeProbe::healthy();
    probe.thermal = Ok(cool(75.0));
    let mut worker = FakeWorker::silent();
    let clock = ScriptClock::new();
    let report = supervise(&Policy::e28_host(), &mut probe, &mut worker, &clock, true);
    assert_eq!(report.status, Status::ThermalStop);
    assert!(!report.worker_started);

    let mut rising = RisingProbe {
        reads: 0,
        inner: FakeProbe::healthy(),
    };
    let mut worker = FakeWorker::silent();
    let clock = ScriptClock::new();
    let report = supervise(&Policy::e28_host(), &mut rising, &mut worker, &clock, true);
    assert_eq!(report.status, Status::ThermalStop);
    assert!(report.worker_started);
    assert!(!report.launch_permission_issued);
    assert!(report.requires_owner_recovery);
}

struct RisingProbe {
    inner: FakeProbe,
    reads: u32,
}

impl Probe for RisingProbe {
    fn boot_witness(&mut self) -> Result<BootWitness, ProbeError> {
        self.inner.boot_witness()
    }

    fn thermal(&mut self) -> Result<ThermalSample, ProbeError> {
        self.reads += 1;
        if self.reads == 1 {
            Ok(cool(50.0))
        } else {
            Ok(cool(60.0))
        }
    }

    fn journal_since(&mut self) -> Result<JournalWindow, ProbeError> {
        self.inner.journal_since()
    }
}

#[test]
fn flagged_journal_and_truncation_fail_closed() {
    let mut probe = FakeProbe::healthy();
    probe.journal.lines = vec!["NVRM: Xid 79, pid=1".to_owned()];
    let mut worker = FakeWorker::silent();
    let clock = ScriptClock::new();
    let report = supervise(&Policy::e28_host(), &mut probe, &mut worker, &clock, true);
    assert_eq!(report.status, Status::HostKernelEventStop);
    assert!(!report.worker_started);

    probe.journal.lines = vec!["ok".to_owned(); 1001];
    let report = supervise(&Policy::e28_host(), &mut probe, &mut worker, &clock, true);
    assert_eq!(report.status, Status::JournalTruncationUnverified);
}

#[test]
fn successful_mock_session_samples_through_the_case_and_stays_unqualified() {
    let clock = ScriptClock::new();
    let mut worker = FakeWorker::timed(&clock, 200, 400, pass_report());
    let mut probe = FakeProbe::healthy();
    let report = supervise(&Policy::e28_host(), &mut probe, &mut worker, &clock, true);
    assert_eq!(report.status, Status::CandidateNumericalPassNotQualified);
    assert_eq!(
        report.status.as_str(),
        "CANDIDATE_NUMERICAL_PASS_NOT_QUALIFIED"
    );
    assert!(report.worker_started);
    assert!(report.launch_permission_issued);
    assert_eq!(report.worker_reaped, Some(true));
    assert!(!report.requires_owner_recovery);
    assert!(report.journal_witness);
    assert!(report.thermal_samples_c.len() >= 2);
    assert!(!report.production_ready);
    assert_eq!(worker.log.borrow().as_slice(), ["start", "launch"]);
}

#[test]
fn deadline_terminates_then_kills_and_requires_recovery() {
    let mut policy = Policy::e28_host();
    policy.total_ms = 500;
    let mut probe = FakeProbe::healthy();
    let mut worker = FakeWorker::silent();
    let clock = ScriptClock::new();
    let report = supervise(&policy, &mut probe, &mut worker, &clock, true);
    assert_eq!(report.status, Status::SupervisorDeadline);
    assert!(report.worker_started);
    assert!(!report.launch_permission_issued);
    assert_eq!(report.worker_reaped, Some(true));
    assert!(report.requires_owner_recovery);
    assert_eq!(
        worker.log.borrow().as_slice(),
        ["start", "terminate", "join"]
    );
}

#[test]
fn unreaped_worker_stays_an_owner_recovery() {
    let mut policy = Policy::e28_host();
    policy.total_ms = 500;
    let mut probe = FakeProbe::healthy();
    let mut worker = FakeWorker::silent();
    worker.stubborn.set(true);
    let clock = ScriptClock::new();
    let report = supervise(&policy, &mut probe, &mut worker, &clock, true);
    assert_eq!(report.status, Status::SupervisorDeadline);
    assert_eq!(report.worker_reaped, Some(false));
    assert!(report.requires_owner_recovery);
    assert!(worker.log.borrow().contains(&"kill"));
}

#[test]
fn sample_gap_and_stalled_clock_fail_closed() {
    let mut probe = FakeProbe::healthy();
    let mut worker = FakeWorker::silent();
    let clock = ScriptClock::new();
    clock.jump.set(Some(1_000));
    let mut policy = Policy::e28_host();
    policy.total_ms = 60_000;
    let report = supervise(&policy, &mut probe, &mut worker, &clock, true);
    assert_eq!(report.status, Status::ThermalSampleGap);
    assert!(report.requires_owner_recovery);

    let clock = ScriptClock::new();
    clock.stall.set(true);
    let report = supervise(&policy, &mut probe, &mut worker, &clock, true);
    assert_eq!(report.status, Status::SupervisorClockStalled);
}

#[test]
fn cleanup_fault_does_not_count_as_success() {
    let clock = ScriptClock::new();
    let mut worker = FakeWorker::timed(
        &clock,
        200,
        400,
        WorkerReport {
            binding: Policy::e28_host().binding,
            outcome: WorkerOutcome::Pass,
            cleanup_errors: vec!["CUDA_FREE_UNCONFIRMED".to_owned()],
            live_bytes_after_close: 0,
        },
    );
    let mut probe = FakeProbe::healthy();
    let report = supervise(&Policy::e28_host(), &mut probe, &mut worker, &clock, true);
    assert_eq!(report.status, Status::CleanupFailed);
    assert!(report.requires_owner_recovery);
    assert!(!report.production_ready);
}

#[test]
fn identity_mismatch_and_missing_telemetry_fail_closed() {
    let mut probe = FakeProbe::healthy();
    probe.thermal = Ok(ThermalSample {
        pci: "00000000:02:00.0".to_owned(),
        compute_cap: "7.5".to_owned(),
        temp_c: 40.0,
    });
    let mut worker = FakeWorker::silent();
    let clock = ScriptClock::new();
    let report = supervise(&Policy::e28_host(), &mut probe, &mut worker, &clock, true);
    assert_eq!(report.status, Status::TelemetryIdentityUnverified);
    assert!(!report.worker_started);
    assert!(worker.log.borrow().is_empty());

    probe.thermal = Err(ProbeError::Unavailable);
    let report = supervise(&Policy::e28_host(), &mut probe, &mut worker, &clock, true);
    assert_eq!(report.status, Status::TelemetryUnavailable);
    assert!(!report.worker_started);
}

#[test]
fn nonzero_or_unwitnessed_exit_never_succeeds() {
    for status in [Some(3), None] {
        let clock = ScriptClock::new();
        let mut worker = FakeWorker::timed(&clock, 200, 400, pass_report());
        worker.finish_exit.set(status);
        let mut probe = FakeProbe::healthy();
        let report = supervise(&Policy::e28_host(), &mut probe, &mut worker, &clock, true);
        assert_eq!(report.status, Status::WorkerExitUnverified);
        assert!(report.requires_owner_recovery);
        assert_eq!(report.worker_reaped, Some(status.is_some()));
    }
}

#[test]
fn ambiguous_start_is_stopped_and_reaped() {
    let clock = ScriptClock::new();
    let mut worker = FakeWorker::silent();
    worker.start_fault.set(true);
    let mut probe = FakeProbe::healthy();
    let report = supervise(&Policy::e28_host(), &mut probe, &mut worker, &clock, true);
    assert_eq!(report.status, Status::WorkerStartRefused);
    assert!(!report.worker_started);
    assert!(report.requires_owner_recovery);
    assert_eq!(report.worker_reaped, Some(true));
    assert!(worker.log.borrow().contains(&"terminate"));
}

#[test]
fn grant_latency_counts_against_case_deadline() {
    let clock = ScriptClock::new();
    let mut worker = FakeWorker::timed(&clock, 200, 400, pass_report());
    worker.grant_delay.set(5_000);
    let mut probe = FakeProbe::healthy();
    let report = supervise(&Policy::e28_host(), &mut probe, &mut worker, &clock, true);
    assert_eq!(report.status, Status::SupervisorDeadline);
    assert!(report.launch_permission_issued);
    assert!(report.requires_owner_recovery);
}

#[test]
fn early_message_at_same_clock_is_consumed() {
    let clock = ScriptClock::new();
    clock.immediate_message.set(true);
    let mut worker = FakeWorker::timed(&clock, 0, 400, pass_report());
    worker.ready_delay_poll.set(true);
    let mut probe = FakeProbe::healthy();
    let report = supervise(&Policy::e28_host(), &mut probe, &mut worker, &clock, true);
    assert_eq!(report.status, Status::CandidateNumericalPassNotQualified);
}

#[test]
fn foreign_job_receipt_cannot_succeed() {
    let clock = ScriptClock::new();
    let mut receipt = pass_report();
    receipt.binding.output_sha256[0] = 1;
    let mut worker = FakeWorker::timed(&clock, 200, 400, receipt);
    let mut probe = FakeProbe::healthy();
    let report = supervise(&Policy::e28_host(), &mut probe, &mut worker, &clock, true);
    assert_eq!(report.status, Status::WorkerResultUnverified);
    assert!(report.requires_owner_recovery);
}

struct SlowProbe {
    clock: Rc<Cell<u64>>,
    slow: &'static str,
    inner: FakeProbe,
}
impl Probe for SlowProbe {
    fn boot_witness(&mut self) -> Result<BootWitness, ProbeError> {
        if self.slow == "boot" {
            self.clock.set(60_000);
        }
        self.inner.boot_witness()
    }
    fn thermal(&mut self) -> Result<ThermalSample, ProbeError> {
        if self.slow == "thermal" {
            self.clock.set(60_000);
        }
        self.inner.thermal()
    }
    fn journal_since(&mut self) -> Result<JournalWindow, ProbeError> {
        if self.slow == "journal" {
            self.clock.set(60_000);
        }
        self.inner.journal_since()
    }
}
#[test]
fn synchronous_probe_overruns_fail_before_worker_start() {
    for slow in ["boot", "thermal", "journal"] {
        let clock = ScriptClock::new();
        let mut probe = SlowProbe {
            clock: Rc::clone(&clock.now),
            slow,
            inner: FakeProbe::healthy(),
        };
        let mut worker = FakeWorker::silent();
        let report = supervise(&Policy::e28_host(), &mut probe, &mut worker, &clock, true);
        assert_eq!(report.status, Status::SupervisorDeadline);
        assert!(!report.worker_started);
    }
}

struct ReservedProbe {
    time: Rc<Cell<u64>>,
    inner: FakeProbe,
}
impl Probe for ReservedProbe {
    fn observation_reserve_ms(&self) -> u64 {
        50
    }
    fn boot_witness(&mut self) -> Result<BootWitness, ProbeError> {
        self.inner.boot_witness()
    }
    fn thermal(&mut self) -> Result<ThermalSample, ProbeError> {
        self.time.set(self.time.get() + 20);
        self.inner.thermal()
    }
    fn journal_since(&mut self) -> Result<JournalWindow, ProbeError> {
        self.inner.journal_since()
    }
}
#[test]
fn reserved_observation_starts_before_hard_cadence() {
    let clock = ScriptClock::new();
    let mut probe = ReservedProbe {
        time: Rc::clone(&clock.now),
        inner: FakeProbe::healthy(),
    };
    let mut worker = FakeWorker::timed(&clock, 200, 400, pass_report());
    let report = supervise(&Policy::e28_host(), &mut probe, &mut worker, &clock, true);
    assert_eq!(report.status, Status::CandidateNumericalPassNotQualified);
    assert!(report.thermal_samples_c.len() >= 3);
}

struct UnreapedProbe(Rc<Cell<u64>>);
impl Probe for UnreapedProbe {
    fn boot_witness(&mut self) -> Result<BootWitness, ProbeError> {
        self.0.set(60_001);
        Err(ProbeError::Cleanup)
    }
    fn thermal(&mut self) -> Result<ThermalSample, ProbeError> {
        panic!("unexpected thermal")
    }
    fn journal_since(&mut self) -> Result<JournalWindow, ProbeError> {
        panic!("unexpected journal")
    }
}
#[test]
fn probe_cleanup_failure_is_not_hidden_by_deadline() {
    let clock = ScriptClock::new();
    let mut probe = UnreapedProbe(Rc::clone(&clock.now));
    let mut worker = FakeWorker::silent();
    let report = supervise(&Policy::e28_host(), &mut probe, &mut worker, &clock, true);
    assert_eq!(report.status, Status::TelemetryCleanupUnverified);
    assert!(report.requires_owner_recovery);
    assert!(!report.worker_started);
}
