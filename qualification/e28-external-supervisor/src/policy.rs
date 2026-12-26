//! Deadline, thermal cadence, and journal-witness policy.

use crate::{LIVE_SUPERVISION_ENABLED, PRODUCTION_READY};

/// Monotonic clock used by the supervisor. Tests supply a virtual clock.
pub trait MonoClock {
    /// Milliseconds since an arbitrary origin. Must not go backwards.
    fn now_ms(&self) -> u64;
    /// Wait until `at_ms` or until a worker message may be ready.
    fn wait_until(&self, at_ms: u64) -> Wait;
}

/// Why a wait returned.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Wait {
    /// The clock reached the requested time with no worker message.
    Timeout,
    /// The worker may have a message.
    Message,
}

/// Host observations. Implementations used in tests never spawn processes.
pub trait Probe {
    /// Positive current-boot kernel journal witness.
    ///
    /// # Errors
    ///
    /// Returns [`ProbeError`] when the journal cannot be read.
    fn boot_witness(&mut self) -> Result<BootWitness, ProbeError>;
    /// One thermal and identity sample.
    ///
    /// # Errors
    ///
    /// Returns [`ProbeError`] when the sample command fails or the identity is unusable.
    fn thermal(&mut self) -> Result<ThermalSample, ProbeError>;
    /// Kernel lines at or after the session start, already split.
    ///
    /// # Errors
    ///
    /// Returns [`ProbeError`] when the journal command fails.
    fn journal_since(&mut self) -> Result<JournalWindow, ProbeError>;
}

/// The worker control could not be applied.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct WorkerFault;

/// Worker process control. The supervisor owns the stop sequence.
pub trait Worker {
    /// Start the worker. Called only after preflight succeeds.
    ///
    /// # Errors
    ///
    /// Returns [`WorkerFault`] when the process was not created.
    fn start(&mut self) -> Result<(), WorkerFault>;
    /// Next protocol message, if one is already available.
    fn poll(&mut self) -> Option<WorkerMessage>;
    /// Grant the single launch. Called only after a fresh sample.
    ///
    /// # Errors
    ///
    /// Returns [`WorkerFault`] when the grant cannot be delivered.
    fn allow_launch(&mut self) -> Result<(), WorkerFault>;
    /// Whether the OS still has the worker.
    fn is_alive(&self) -> bool;
    /// Ask the worker to exit.
    fn terminate(&mut self);
    /// Force the worker to exit.
    fn kill(&mut self);
    /// Wait up to `grace_ms` for the worker to disappear.
    fn join_ms(&mut self, grace_ms: u64);
}

/// One current-boot kernel record plus the native boot id.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BootWitness {
    /// `_BOOT_ID` from the journal record, 32 lowercase hex digits.
    pub boot_id: String,
    /// `_TRANSPORT`. Must be `kernel`.
    pub transport: String,
    /// Non-empty `__CURSOR`.
    pub cursor: String,
    /// `/proc/sys/kernel/random/boot_id` without dashes.
    pub native_boot_id: String,
}

/// One GPU identity and temperature sample.
#[derive(Debug, Clone, PartialEq)]
pub struct ThermalSample {
    /// Normalized PCI bus id.
    pub pci: String,
    /// Compute capability text, for example `7.5`.
    pub compute_cap: String,
    /// Degrees Celsius.
    pub temp_c: f64,
}

/// Kernel journal text collected since the session start.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct JournalWindow {
    /// Lines, without a truncation marker supplied by the caller.
    pub lines: Vec<String>,
}

/// Probe failure before policy classification.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ProbeError {
    /// Command missing, non-zero, timed out, or produced stderr.
    Unavailable,
    /// PCI, compute capability, or temperature could not be trusted.
    Identity,
    /// Journal command did not prove it can read the current boot.
    JournalAccess,
}

/// Worker protocol message.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum WorkerMessage {
    /// Context is up and the worker is waiting for launch permission.
    Ready,
    /// Terminal worker receipt.
    Finished(WorkerReport),
}

/// Facts the supervisor checks before it accepts a worker result.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WorkerReport {
    /// Worker-declared outcome. Only [`WorkerOutcome::Pass`] can succeed.
    pub outcome: WorkerOutcome,
    /// Cleanup failures. An empty list is required for success.
    pub cleanup_errors: Vec<String>,
    /// Device bytes still charged after close. Success requires zero.
    pub live_bytes_after_close: u64,
}

/// Worker-declared outcome. The supervisor does not reinterpret a fault as success.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum WorkerOutcome {
    /// Numerical comparison passed and cleanup was attempted.
    Pass,
    /// Any fault, mismatch, or uncertain execution.
    Fault,
}

/// Session budgets and host limits.
#[derive(Debug, Clone, PartialEq)]
pub struct Policy {
    /// Whole session budget, in milliseconds, including preflight and cleanup.
    pub total_ms: u64,
    /// Budget after launch permission, in milliseconds.
    pub case_ms: u64,
    /// Maximum gap between thermal samples, in milliseconds.
    pub sample_ms: u64,
    /// Grace after terminate and again after kill, in milliseconds.
    pub reap_grace_ms: u64,
    /// Normalized PCI id that every sample must report.
    pub expected_pci: String,
    /// Compute capability text that every sample must report.
    pub expected_compute_cap: String,
    /// Inclusive temperature stop, in degrees Celsius.
    pub max_temp_c: f64,
    /// Inclusive rise from the first sample, in degrees Celsius.
    pub max_rise_c: f64,
    /// Journal line count at or above this value is an unverified truncation.
    pub journal_line_cap: usize,
}

impl Policy {
    /// Bounds from the E28 host profile: 60 s total, 5 s case, 200 ms cadence,
    /// 75 C, and a 10 C rise.
    #[must_use]
    pub fn e28_host() -> Self {
        Self {
            total_ms: 60_000,
            case_ms: 5_000,
            sample_ms: 200,
            reap_grace_ms: 1_000,
            expected_pci: "00000000:01:00.0".to_owned(),
            expected_compute_cap: "7.5".to_owned(),
            max_temp_c: 75.0,
            max_rise_c: 10.0,
            journal_line_cap: 1001,
        }
    }
}

/// Closed-session status. Success is only [`Status::CandidateNumericalPassNotQualified`].
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Status {
    /// Live host entry is closed.
    LiveSourceHold,
    /// Monotonic budget expired.
    SupervisorDeadline,
    /// Clock did not advance, so the cadence cannot be trusted.
    SupervisorClockStalled,
    /// Thermal or journal command failed.
    TelemetryUnavailable,
    /// PCI, compute capability, or temperature was not usable.
    TelemetryIdentityUnverified,
    /// Temperature limit or rise limit was hit.
    ThermalStop,
    /// A sample interval passed with no sample.
    ThermalSampleGap,
    /// Current-boot journal access was not positively shown.
    KernelJournalAccessUnverified,
    /// The incremental journal read hit the line cap.
    JournalTruncationUnverified,
    /// A flagged kernel line was present.
    HostKernelEventStop,
    /// Worker process was not created.
    WorkerStartRefused,
    /// Launch grant could not be delivered.
    LaunchNotGranted,
    /// Worker exited or closed the pipe before a receipt.
    WorkerReceiptUnavailable,
    /// Worker sent a receipt before it was ready.
    WorkerNotReady,
    /// Message shape was not part of the protocol.
    WorkerProtocolInvalid,
    /// Receipt fields did not meet the success rule.
    WorkerResultUnverified,
    /// Process exit was not a reaped zero status inside the case budget.
    WorkerExitUnverified,
    /// Cleanup reported a failure or an uncertain free.
    CleanupFailed,
    /// Mock or future worker passed the supervisor's receipt checks.
    ///
    /// This is not a live GPU qualification and it is not production-ready.
    CandidateNumericalPassNotQualified,
}

impl Status {
    /// Stable token for receipts.
    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::LiveSourceHold => "E28_LIVE_SOURCE_HOLD",
            Self::SupervisorDeadline => "SUPERVISOR_DEADLINE",
            Self::SupervisorClockStalled => "SUPERVISOR_CLOCK_STALLED",
            Self::TelemetryUnavailable => "TELEMETRY_UNAVAILABLE",
            Self::TelemetryIdentityUnverified => "TELEMETRY_IDENTITY_UNVERIFIED",
            Self::ThermalStop => "THERMAL_STOP",
            Self::ThermalSampleGap => "THERMAL_SAMPLE_GAP",
            Self::KernelJournalAccessUnverified => "KERNEL_JOURNAL_ACCESS_UNVERIFIED",
            Self::JournalTruncationUnverified => "JOURNAL_TRUNCATION_UNVERIFIED",
            Self::HostKernelEventStop => "HOST_KERNEL_EVENT_STOP",
            Self::WorkerStartRefused => "WORKER_START_REFUSED",
            Self::LaunchNotGranted => "SUPERVISOR_LAUNCH_NOT_GRANTED",
            Self::WorkerReceiptUnavailable => "WORKER_RECEIPT_UNAVAILABLE",
            Self::WorkerNotReady => "CUDA_WORKER_NOT_READY",
            Self::WorkerProtocolInvalid => "WORKER_PROTOCOL_INVALID",
            Self::WorkerResultUnverified => "CUDA_WORKER_RESULT_UNVERIFIED",
            Self::WorkerExitUnverified => "WORKER_EXIT_UNVERIFIED",
            Self::CleanupFailed => "CUDA_CLEANUP_FAILED",
            Self::CandidateNumericalPassNotQualified => "CANDIDATE_NUMERICAL_PASS_NOT_QUALIFIED",
        }
    }
}

/// Session receipt. `production_ready` stays false.
#[derive(Debug, Clone, PartialEq)]
#[allow(clippy::struct_excessive_bools)]
pub struct Report {
    /// Final status token.
    pub status: Status,
    /// True after `Worker::start` returns success.
    pub worker_started: bool,
    /// True after launch permission is delivered.
    pub launch_permission_issued: bool,
    /// `Some(false)` when terminate and kill did not reap the worker.
    pub worker_reaped: Option<bool>,
    /// True when a started worker did not finish as a verified success.
    pub requires_owner_recovery: bool,
    /// Temperature samples in order. Empty when preflight did not sample.
    pub thermal_samples_c: Vec<f64>,
    /// True after a positive boot witness was accepted.
    pub journal_witness: bool,
    /// Always false.
    pub production_ready: bool,
    /// Always false.
    pub automatic_retry_allowed: bool,
}

impl Report {
    /// Receipt for the static hold. No worker and no samples.
    #[must_use]
    pub const fn hold() -> Self {
        Self {
            status: Status::LiveSourceHold,
            worker_started: false,
            launch_permission_issued: false,
            worker_reaped: None,
            requires_owner_recovery: false,
            thermal_samples_c: Vec::new(),
            journal_witness: false,
            production_ready: false,
            automatic_retry_allowed: false,
        }
    }
}

/// Live host session constructor.
///
/// The constant hold makes this return before any command. The body stays a
/// refusal so a true constant still does not spawn `journalctl` or `nvidia-smi`
/// from this crate.
#[must_use]
pub(crate) fn host_session_refused() -> Report {
    let _ = (LIVE_SUPERVISION_ENABLED, PRODUCTION_READY);
    Report::hold()
}

struct Session<'a> {
    policy: &'a Policy,
    total_deadline: u64,
    active_deadline: u64,
    last_sample: Option<u64>,
    initial_temp: Option<f64>,
    boot_id: Option<String>,
    report: Report,
}

/// Run the external supervisor policy.
///
/// `live_allowed` is the caller's gate. The live binary passes
/// [`LIVE_SUPERVISION_ENABLED`], which is false. Tests pass true only with
/// mocks. A false gate returns before any probe or worker call.
#[must_use]
pub fn supervise<P, W, C>(
    policy: &Policy,
    probe: &mut P,
    worker: &mut W,
    clock: &C,
    live_allowed: bool,
) -> Report
where
    P: Probe,
    W: Worker,
    C: MonoClock,
{
    if !live_allowed {
        return Report::hold();
    }
    let total_deadline = clock.now_ms().saturating_add(policy.total_ms);
    let mut session = Session {
        policy,
        total_deadline,
        active_deadline: total_deadline,
        last_sample: None,
        initial_temp: None,
        boot_id: None,
        report: Report::hold(),
    };
    session.report.status = Status::WorkerResultUnverified;
    let outcome = session_body(&mut session, probe, worker, clock);
    session.report.status = outcome;
    if session.report.worker_started {
        let reaped = stop_worker(worker, policy.reap_grace_ms);
        session.report.worker_reaped = Some(reaped);
        if !reaped || outcome != Status::CandidateNumericalPassNotQualified {
            session.report.requires_owner_recovery = true;
        }
    }
    session.report.production_ready = false;
    session.report.automatic_retry_allowed = false;
    session.report
}

fn session_body<P, W, C>(
    session: &mut Session<'_>,
    probe: &mut P,
    worker: &mut W,
    clock: &C,
) -> Status
where
    P: Probe,
    W: Worker,
    C: MonoClock,
{
    if let Err(status) = preflight(session, probe, clock) {
        return status;
    }
    if worker.start().is_err() {
        return Status::WorkerStartRefused;
    }
    session.report.worker_started = true;
    let ready = match await_message(session, probe, worker, clock) {
        Ok(message) => message,
        Err(status) => return status,
    };
    if matches!(ready, WorkerMessage::Finished(_)) {
        return Status::WorkerNotReady;
    }
    if !matches!(ready, WorkerMessage::Ready) {
        return Status::WorkerProtocolInvalid;
    }
    if let Err(status) = observe(session, probe, clock, true) {
        return status;
    }
    if worker.allow_launch().is_err() {
        return Status::LaunchNotGranted;
    }
    session.report.launch_permission_issued = true;
    let now = clock.now_ms();
    session.active_deadline = session
        .total_deadline
        .min(now.saturating_add(session.policy.case_ms));
    let finished = match await_message(session, probe, worker, clock) {
        Ok(WorkerMessage::Finished(report)) => report,
        Ok(WorkerMessage::Ready) => return Status::WorkerProtocolInvalid,
        Err(status) => return status,
    };
    if let Err(status) = verify_report(&finished) {
        return status;
    }
    if let Err(status) = observe(session, probe, clock, true) {
        return status;
    }
    if clock.now_ms() >= session.active_deadline || worker.is_alive() {
        return Status::WorkerExitUnverified;
    }
    Status::CandidateNumericalPassNotQualified
}

fn preflight<P, C>(session: &mut Session<'_>, probe: &mut P, clock: &C) -> Result<(), Status>
where
    P: Probe,
    C: MonoClock,
{
    accept_witness(session, probe.boot_witness().map_err(status_from_probe)?)?;
    observe(session, probe, clock, true)
}

fn await_message<P, W, C>(
    session: &mut Session<'_>,
    probe: &mut P,
    worker: &mut W,
    clock: &C,
) -> Result<WorkerMessage, Status>
where
    P: Probe,
    W: Worker,
    C: MonoClock,
{
    loop {
        let now = clock.now_ms();
        if now >= session.active_deadline {
            return Err(Status::SupervisorDeadline);
        }
        observe(session, probe, clock, false)?;
        if let Some(message) = worker.poll() {
            return Ok(message);
        }
        if !worker.is_alive() {
            return Err(Status::WorkerReceiptUnavailable);
        }
        let next = next_wake(session, now);
        let before = clock.now_ms();
        let _ = clock.wait_until(next);
        if clock.now_ms() <= before {
            return Err(Status::SupervisorClockStalled);
        }
    }
}

fn next_wake(session: &Session<'_>, now: u64) -> u64 {
    let sample_at = session
        .last_sample
        .unwrap_or(now)
        .saturating_add(session.policy.sample_ms);
    sample_at.min(session.active_deadline)
}

fn observe<P, C>(
    session: &mut Session<'_>,
    probe: &mut P,
    clock: &C,
    force: bool,
) -> Result<(), Status>
where
    P: Probe,
    C: MonoClock,
{
    let now = clock.now_ms();
    if now >= session.active_deadline {
        return Err(Status::SupervisorDeadline);
    }
    if let Some(previous) = session.last_sample {
        if now > previous.saturating_add(session.policy.sample_ms) {
            return Err(Status::ThermalSampleGap);
        }
        if !force && now < previous.saturating_add(session.policy.sample_ms) {
            return Ok(());
        }
    }
    accept_witness(session, probe.boot_witness().map_err(status_from_probe)?)?;
    let sample = probe.thermal().map_err(status_from_probe)?;
    check_thermal(session, &sample)?;
    session.report.thermal_samples_c.push(sample.temp_c);
    session.initial_temp.get_or_insert(sample.temp_c);
    let window = probe.journal_since().map_err(status_from_probe)?;
    check_journal(session.policy, &window)?;
    session.last_sample = Some(now);
    Ok(())
}

fn accept_witness(session: &mut Session<'_>, witness: BootWitness) -> Result<(), Status> {
    if !is_boot_id(&witness.boot_id)
        || witness.boot_id != witness.native_boot_id
        || witness.transport != "kernel"
        || witness.cursor.is_empty()
    {
        return Err(Status::KernelJournalAccessUnverified);
    }
    if session
        .boot_id
        .as_ref()
        .is_some_and(|id| id != &witness.boot_id)
    {
        return Err(Status::KernelJournalAccessUnverified);
    }
    session.boot_id = Some(witness.boot_id);
    session.report.journal_witness = true;
    Ok(())
}

fn is_boot_id(value: &str) -> bool {
    value.len() == 32
        && value
            .bytes()
            .all(|byte| byte.is_ascii_hexdigit() && !byte.is_ascii_uppercase())
}

fn check_thermal(session: &Session<'_>, sample: &ThermalSample) -> Result<(), Status> {
    if sample.pci != session.policy.expected_pci
        || sample.compute_cap != session.policy.expected_compute_cap
        || !sample.temp_c.is_finite()
        || sample.temp_c < 0.0
    {
        return Err(Status::TelemetryIdentityUnverified);
    }
    if sample.temp_c >= session.policy.max_temp_c {
        return Err(Status::ThermalStop);
    }
    if let Some(initial) = session.initial_temp {
        if sample.temp_c - initial >= session.policy.max_rise_c {
            return Err(Status::ThermalStop);
        }
    }
    Ok(())
}

fn check_journal(policy: &Policy, window: &JournalWindow) -> Result<(), Status> {
    if window.lines.len() >= policy.journal_line_cap {
        return Err(Status::JournalTruncationUnverified);
    }
    if window.lines.iter().any(|line| flagged_kernel_line(line)) {
        return Err(Status::HostKernelEventStop);
    }
    Ok(())
}

fn flagged_kernel_line(line: &str) -> bool {
    let lower = line.to_ascii_lowercase();
    if lower.contains("fallen off") {
        return true;
    }
    lower
        .split(|character: char| !character.is_ascii_alphanumeric())
        .any(|word| matches!(word, "xid" | "nvrm" | "aer" | "pcie" | "acpi"))
}

fn verify_report(report: &WorkerReport) -> Result<(), Status> {
    if report.outcome != WorkerOutcome::Pass {
        return Err(Status::WorkerResultUnverified);
    }
    if !report.cleanup_errors.is_empty() {
        return Err(Status::CleanupFailed);
    }
    if report.live_bytes_after_close != 0 {
        return Err(Status::WorkerResultUnverified);
    }
    Ok(())
}

fn stop_worker<W: Worker>(worker: &mut W, grace_ms: u64) -> bool {
    if worker.is_alive() {
        worker.terminate();
        worker.join_ms(grace_ms);
    }
    if worker.is_alive() {
        worker.kill();
        worker.join_ms(grace_ms);
    }
    !worker.is_alive()
}

fn status_from_probe(error: ProbeError) -> Status {
    match error {
        ProbeError::Unavailable => Status::TelemetryUnavailable,
        ProbeError::Identity => Status::TelemetryIdentityUnverified,
        ProbeError::JournalAccess => Status::KernelJournalAccessUnverified,
    }
}

#[cfg(test)]
mod tests {
    use super::flagged_kernel_line;

    #[test]
    fn kernel_flags_match_words_and_the_fallen_off_phrase() {
        assert!(flagged_kernel_line("NVRM: Xid 31"));
        assert!(flagged_kernel_line("AER: PCIe bus error"));
        assert!(flagged_kernel_line("ACPI error"));
        assert!(flagged_kernel_line("GPU has fallen off the bus"));
        assert!(!flagged_kernel_line("taxonomy of packed kernels"));
    }
}
