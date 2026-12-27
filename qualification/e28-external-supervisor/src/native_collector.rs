//! Native collector contract and a statically held host command source.
//! Offline tests inject an independently controlled source. No GPU launch.
use crate::capture::{capture, CaptureFault};
use crate::journal::{thermal_csv, JournalChain};
use crate::{
    BootWitness, JournalWindow, Probe, ProbeError, ThermalSample, LIVE_SUPERVISION_ENABLED,
};
use std::process::Command;
use std::time::{Duration, Instant};

/// Exact typed observation request; no caller-supplied executable.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Query {
    /// Independent native boot identity.
    Boot,
    /// Most recent visible current-boot kernel record.
    Anchor {
        /// Canonical boot ID.
        boot: String,
    },
    /// Inclusive, unfiltered-by-content kernel cursor read.
    Delta {
        /// Canonical boot ID.
        boot: String,
        /// Exact previous cursor.
        cursor: String,
    },
    /// One fixed E28 device identity and temperature.
    Thermal,
}

impl Query {
    fn command(&self) -> Command {
        let mut cmd = match self {
            Self::Boot => {
                let mut c = Command::new("/usr/bin/cat");
                c.arg("/proc/sys/kernel/random/boot_id");
                c
            }
            Self::Thermal => {
                let mut c = Command::new("/usr/bin/nvidia-smi");
                c.args([
                    "--id=00000000:01:00.0",
                    "--query-gpu=pci.bus_id,compute_cap,temperature.gpu",
                    "--format=csv,noheader,nounits",
                ]);
                c
            }
            Self::Anchor { boot } | Self::Delta { boot, .. } => {
                let mut c = Command::new("/usr/bin/journalctl");
                c.args([
                    "--system",
                    "--dmesg",
                    "--no-pager",
                    "--output=export",
                    "--output-fields=_TRANSPORT,MESSAGE",
                ]);
                c.arg(format!("--boot={boot}"));
                match self {
                    Self::Anchor { .. } => {
                        c.arg("--lines=1");
                    }
                    Self::Delta { cursor, .. } => {
                        c.args(["--lines=all", &format!("--cursor={cursor}")]);
                    }
                    _ => unreachable!(),
                }
                c
            }
        };
        cmd.env_clear()
            .env("LC_ALL", "C")
            .env("PATH", "/usr/bin:/bin");
        cmd
    }
}

/// Independent observation source with a common monotonic deadline.
pub trait Source {
    /// Execute one exact observation under the supplied deadline.
    /// # Errors
    /// Returns typed failures, including cleanup failure; no empty fallback.
    fn query(&mut self, query: &Query, deadline: Instant) -> Result<Vec<u8>, ProbeError>;
}

/// Real command projection, permanently held by the current source constant.
pub struct HostSource;

impl Source for HostSource {
    fn query(&mut self, query: &Query, deadline: Instant) -> Result<Vec<u8>, ProbeError> {
        if !LIVE_SUPERVISION_ENABLED {
            return Err(ProbeError::Unavailable);
        }
        // A future live admission must first establish process containment,
        // command identity and the confirmed window. No shell is involved.
        capture(query.command(), deadline, Duration::from_millis(100)).map_err(|fault| {
            if fault == CaptureFault::Unreaped {
                ProbeError::Cleanup
            } else {
                ProbeError::Unavailable
            }
        })
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Phase {
    Boot,
    Thermal,
    Delta,
    Failed,
}

/// Ordered one-session collector. The complete observation shares one deadline;
/// any failure poisons it. The host projection itself remains held.
pub struct NativeCollector<S> {
    source: S,
    phase: Phase,
    chain: Option<JournalChain>,
    boot: Option<String>,
    session_deadline: Instant,
    observation_deadline: Instant,
    reserve_ms: u64,
}

fn canonical_boot(bytes: &[u8]) -> Result<String, ProbeError> {
    let text = std::str::from_utf8(bytes).map_err(|_| ProbeError::JournalAccess)?;
    let uuid = text.strip_suffix('\n').ok_or(ProbeError::JournalAccess)?;
    let fields: Vec<_> = uuid.split('-').collect();
    if fields.len() != 5
        || !fields.iter().zip([8, 4, 4, 4, 12]).all(|(s, n)| {
            s.len() == n
                && s.bytes()
                    .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        })
    {
        return Err(ProbeError::JournalAccess);
    }
    Ok(fields.concat())
}

impl<S: Source> NativeCollector<S> {
    /// Construct with one absolute session deadline and an observation reserve.
    /// # Errors
    /// Refuses zero budget or an already expired session.
    pub fn new(source: S, session_deadline: Instant, reserve_ms: u64) -> Result<Self, ProbeError> {
        if reserve_ms == 0 || Instant::now() >= session_deadline {
            return Err(ProbeError::Unavailable);
        }
        Ok(Self {
            source,
            phase: Phase::Boot,
            chain: None,
            boot: None,
            session_deadline,
            observation_deadline: Instant::now(),
            reserve_ms,
        })
    }

    fn bounded_query(&mut self, query: &Query) -> Result<Vec<u8>, ProbeError> {
        if Instant::now() >= self.observation_deadline {
            return Err(ProbeError::Unavailable);
        }
        // Preserve unreaped-child recovery even if a source overran its budget.
        let result = self.source.query(query, self.observation_deadline);
        if matches!(result, Err(ProbeError::Cleanup)) {
            return result;
        }
        if Instant::now() >= self.observation_deadline {
            return Err(ProbeError::Unavailable);
        }
        result
    }

    fn enter(&mut self, expected: Phase) -> Result<(), ProbeError> {
        let valid = self.phase == expected;
        self.phase = Phase::Failed;
        if valid {
            Ok(())
        } else {
            Err(ProbeError::Unavailable)
        }
    }

    fn read_boot(&mut self) -> Result<String, ProbeError> {
        canonical_boot(&self.bounded_query(&Query::Boot)?)
    }

    /// Reclaim a fixture source for inspection after a session.
    #[must_use]
    pub fn into_source(self) -> S {
        self.source
    }
}

impl<S: Source> Probe for NativeCollector<S> {
    fn observation_reserve_ms(&self) -> u64 {
        self.reserve_ms
    }

    fn boot_witness(&mut self) -> Result<BootWitness, ProbeError> {
        self.enter(Phase::Boot)?;
        let now = Instant::now();
        self.observation_deadline = now
            .checked_add(Duration::from_millis(self.reserve_ms))
            .ok_or(ProbeError::Unavailable)?
            .min(self.session_deadline);
        let boot = self.read_boot()?;
        let witness = if let Some(chain) = &self.chain {
            if self.boot.as_ref() != Some(&boot) {
                return Err(ProbeError::JournalAccess);
            }
            BootWitness {
                boot_id: boot.clone(),
                transport: "kernel".to_owned(),
                cursor: chain.cursor().to_owned(),
                native_boot_id: boot.clone(),
            }
        } else {
            let raw = self.bounded_query(&Query::Anchor { boot: boot.clone() })?;
            if self.read_boot()? != boot {
                return Err(ProbeError::JournalAccess);
            }
            let (chain, witness) = JournalChain::start(&boot, &raw)?;
            self.chain = Some(chain);
            self.boot = Some(boot);
            witness
        };
        self.phase = Phase::Thermal;
        Ok(witness)
    }

    fn thermal(&mut self) -> Result<ThermalSample, ProbeError> {
        self.enter(Phase::Thermal)?;
        let sample = thermal_csv(&self.bounded_query(&Query::Thermal)?)?;
        self.phase = Phase::Delta;
        Ok(sample)
    }

    fn journal_since(&mut self) -> Result<JournalWindow, ProbeError> {
        self.enter(Phase::Delta)?;
        let boot = self.boot.clone().ok_or(ProbeError::JournalAccess)?;
        let cursor = self
            .chain
            .as_ref()
            .ok_or(ProbeError::JournalAccess)?
            .cursor()
            .to_owned();
        let bytes = self.bounded_query(&Query::Delta {
            boot: boot.clone(),
            cursor,
        })?;
        if self.read_boot()? != boot {
            return Err(ProbeError::JournalAccess);
        }
        let window = self
            .chain
            .as_mut()
            .ok_or(ProbeError::JournalAccess)?
            .advance(&boot, &bytes)?;
        if Instant::now() >= self.observation_deadline {
            return Err(ProbeError::Unavailable);
        }
        self.phase = Phase::Boot;
        Ok(window)
    }
}

#[cfg(test)]
mod tests {
    use super::{HostSource, Query, Source};
    use crate::ProbeError;
    use std::time::{Duration, Instant};

    #[test]
    fn held_host_source_never_invokes_even_boot_query() {
        assert_eq!(
            HostSource.query(&Query::Boot, Instant::now() + Duration::from_secs(1)),
            Err(ProbeError::Unavailable)
        );
    }

    #[cfg(target_os = "linux")]
    struct OwnerClock(Instant);
    #[cfg(target_os = "linux")]
    impl crate::MonoClock for OwnerClock {
        fn now_ms(&self) -> u64 {
            u64::try_from(self.0.elapsed().as_millis()).unwrap_or(u64::MAX)
        }
        fn wait_until(&self, at_ms: u64) -> crate::Wait {
            std::thread::sleep(Duration::from_millis(
                at_ms.saturating_sub(self.now_ms()).clamp(1, 5),
            ));
            crate::Wait::Timeout
        }
    }
    #[cfg(target_os = "linux")]
    struct OwnerJournalSource {
        output: std::path::PathBuf,
        count: usize,
    }
    #[cfg(target_os = "linux")]
    impl Source for OwnerJournalSource {
        fn query(&mut self, query: &Query, deadline: Instant) -> Result<Vec<u8>, ProbeError> {
            let label = match query {
                Query::Boot => "boot",
                Query::Anchor { .. } => "anchor",
                Query::Delta { .. } => "delta",
                Query::Thermal => return Err(ProbeError::Unavailable),
            };
            let begin = Instant::now();
            let raw = super::capture(query.command(), deadline, Duration::from_millis(100));
            self.count += 1;
            println!(
                "E28_JOURNAL_QUERY seq={} kind={} elapsed_us={} result={:?}",
                self.count,
                label,
                begin.elapsed().as_micros(),
                raw.as_ref().map(Vec::len)
            );
            let raw = raw.map_err(|fault| {
                if fault == super::CaptureFault::Unreaped {
                    ProbeError::Cleanup
                } else {
                    ProbeError::Unavailable
                }
            })?;
            std::fs::write(
                self.output.join(format!("{:04}-{label}.raw", self.count)),
                &raw,
            )
            .map_err(|_| ProbeError::Unavailable)?;
            Ok(raw)
        }
    }

    #[cfg(target_os = "linux")]
    #[test]
    #[ignore = "owner-only managed persistent read-only sensor and synthetic stalled worker"]
    fn owner_persistent_policy_no_compute() {
        use super::NativeCollector;
        use crate::thermal_stream::{PersistentSource, ThermalStream};
        use crate::worker_ipc::IpcWorker;
        use crate::{supervise, MonoClock, Policy, Status, Worker};
        use std::fs;
        use std::os::unix::net::UnixStream;
        use std::path::PathBuf;
        use std::process::Command;

        const {
            assert!(!crate::LIVE_SUPERVISION_ENABLED);
            assert!(!crate::PRODUCTION_READY);
        }
        let address = PathBuf::from(std::env::var_os("E28_PERSISTENT_SENSOR_SOCKET").unwrap());
        let output = PathBuf::from(std::env::var_os("E28_PERSISTENT_JOURNAL_DIR").unwrap());
        assert!(address.is_absolute() && output.is_absolute() && output.is_dir());
        assert_eq!(fs::read_dir(&output).unwrap().count(), 0);
        let mut sensor = ThermalStream::new(UnixStream::connect(address).unwrap()).unwrap();
        let start = Instant::now();
        sensor.warmup(start + Duration::from_secs(5)).unwrap();
        println!("E28_PERSISTENT_WARMUP_MS={}", start.elapsed().as_millis());
        let clock = OwnerClock(Instant::now());
        let mut policy = Policy::e28_host();
        policy.total_ms = 8_000;
        let deadline = clock.0 + Duration::from_millis(policy.total_ms);
        let mut collector = NativeCollector::new(
            PersistentSource::new(OwnerJournalSource { output, count: 0 }, sensor),
            deadline,
            // Reserve 180 ms within the unchanged 200 ms cadence.
            // The first owner trace consumed ~155 ms including journal.
            180,
        )
        .unwrap();
        let mut cmd = Command::new("/usr/bin/python3");
        cmd.args([
            "-I",
            "-B",
            concat!(env!("CARGO_MANIFEST_DIR"), "/tests/fixtures/worker.py"),
            "stall",
        ])
        .env_clear()
        .env("PATH", "/usr/bin:/bin")
        .env("CUDA_VISIBLE_DEVICES", "");
        let mut worker = IpcWorker::new(cmd, deadline);
        let report = supervise(&policy, &mut collector, &mut worker, &clock, true);
        let sensor = collector.into_source().into_thermal();
        let gap = sensor.max_gap().as_micros();
        let exit = worker.reaped_exit_code();
        println!("E28_PERSISTENT_POLICY status={:?} samples={} stream_frames={} gap_us={} journal={} started={} synthetic_grant={} reaped={:?} exit={exit:?} recovery={} retry={} elapsed_ms={}",
            report.status, report.thermal_samples_c.len(), sensor.observations(), gap, report.journal_witness,
            report.worker_started, report.launch_permission_issued, report.worker_reaped,
            report.requires_owner_recovery, report.automatic_retry_allowed, clock.now_ms());
        assert_eq!(report.status, Status::SupervisorDeadline);
        assert!(report.journal_witness && report.worker_started && report.launch_permission_issued);
        assert_eq!(report.worker_reaped, Some(true));
        assert!(exit.is_some_and(|code| code != 0));
        assert!(
            report.requires_owner_recovery
                && !report.automatic_retry_allowed
                && !report.production_ready
        );
        assert!(report.thermal_samples_c.len() >= 20);
        // The cold-start frame is outside policy accounting. At the case
        // deadline one additional fresh frame may have been read, but the
        // policy rejects it before counting it or using it to authorize work.
        let uncounted = sensor.observations() - report.thermal_samples_c.len();
        assert!((1..=2).contains(&uncounted));
        assert!((1..=200_000).contains(&gap));
        assert!(clock.now_ms() < policy.total_ms + 2 * policy.reap_grace_ms);
        drop(sensor);
        println!("E28_PERSISTENT_POLICY_WATCHDOG_PASS_NO_COMPUTE");
    }

    #[cfg(target_os = "linux")]
    #[test]
    #[ignore = "owner-only real statically held CUDA ELF plus managed thermal and journal"]
    fn owner_persistent_held_cuda_no_compute() {
        use super::NativeCollector;
        use crate::thermal_stream::{PersistentSource, ThermalStream};
        use crate::worker_ipc::IpcWorker;
        use crate::{supervise, MonoClock, Policy, Status, Worker};
        use std::fs;
        use std::os::unix::net::UnixStream;
        use std::path::PathBuf;
        use std::process::Command;

        const {
            assert!(!crate::LIVE_SUPERVISION_ENABLED);
            assert!(!crate::PRODUCTION_READY);
        }
        let address = PathBuf::from(std::env::var_os("E28_PERSISTENT_SENSOR_SOCKET").unwrap());
        let output = PathBuf::from(std::env::var_os("E28_PERSISTENT_JOURNAL_DIR").unwrap());
        let held = PathBuf::from(std::env::var_os("E28_HELD_FIXTURE_DIR").unwrap());
        assert!(address.is_absolute() && output.is_absolute() && held.is_absolute());
        assert_eq!(fs::read_dir(&output).unwrap().count(), 0);
        assert!(!held.join("held-admission-receipt.json").exists());
        let mut sensor = ThermalStream::new(UnixStream::connect(address).unwrap()).unwrap();
        sensor
            .warmup(Instant::now() + Duration::from_secs(5))
            .unwrap();
        let clock = OwnerClock(Instant::now());
        let mut policy = Policy::e28_host();
        policy.total_ms = 8_000;
        // Real first fixed-fixture binding, independently calculated CPU digest.
        // The held launcher receives this outer job, but never forwards it or GO.
        policy.binding.session_id = "e28-held-supervised-qualification".to_owned();
        policy.binding.fixture_id = "e28-ternary-first".to_owned();
        policy.binding.output_sha256 = [
            0xc6, 0x84, 0xe8, 0x9b, 0x05, 0xe7, 0x00, 0x67, 0x41, 0x97, 0x8a, 0xaa, 0x98, 0x7b,
            0x4d, 0x88, 0xd0, 0x30, 0x2a, 0xdb, 0x6a, 0x1e, 0x21, 0x72, 0x6b, 0x11, 0x2e, 0xed,
            0x40, 0x13, 0x9e, 0xee,
        ];
        policy.binding.launches = 1;
        let deadline = clock.0 + Duration::from_millis(policy.total_ms);
        let mut collector = NativeCollector::new(
            PersistentSource::new(OwnerJournalSource { output, count: 0 }, sensor),
            deadline,
            180,
        )
        .unwrap();
        let mut cmd = Command::new("/usr/bin/python3");
        cmd.args(["-I", "-B"])
            .arg(held.join("held-cuda-admission.py"))
            .arg("--relay")
            .env("CUDA_VISIBLE_DEVICES", "");
        let mut worker = IpcWorker::new_managed_fixture(cmd, deadline);
        let report = supervise(&policy, &mut collector, &mut worker, &clock, true);
        let sensor = collector.into_source().into_thermal();
        let gap = sensor.max_gap().as_micros();
        println!("E28_PERSISTENT_HELD status={:?} samples={} stream_frames={} gap_us={} journal={} started={} grant={} outer_reaped={:?} recovery={} retry={} elapsed_ms={}",
            report.status,report.thermal_samples_c.len(),sensor.observations(),gap,report.journal_witness,
            report.worker_started,report.launch_permission_issued,report.worker_reaped,
            report.requires_owner_recovery,report.automatic_retry_allowed,clock.now_ms());
        assert_eq!(report.status, Status::WorkerProtocolInvalid);
        assert!(report.journal_witness && report.worker_started);
        assert!(
            !report.launch_permission_issued
                && !report.production_ready
                && !report.automatic_retry_allowed
        );
        assert!(report.requires_owner_recovery);
        // Held denial intentionally does not emit a contained success receipt.
        assert_eq!(report.worker_reaped, Some(false));
        assert_eq!(worker.reaped_exit_code(), None);
        assert!(report.thermal_samples_c.len() >= 2);
        assert!((1..=200_000).contains(&gap));
        assert!(held.join("held-admission-receipt.json").is_file());
        drop(sensor);
        println!("E28_PERSISTENT_HELD_CUDA_PASS_NO_COMPUTE");
    }

    #[cfg(target_os = "linux")]
    #[test]
    #[ignore = "owner-only managed CPU numerical substitution plus actual sensor and journal"]
    fn owner_persistent_numerical_cpu_no_compute() {
        use super::NativeCollector;
        use crate::thermal_stream::{PersistentSource, ThermalStream};
        use crate::worker_ipc::IpcWorker;
        use crate::{supervise, MonoClock, Policy, Status, Worker};
        use std::fs;
        use std::os::unix::net::UnixStream;
        use std::path::PathBuf;
        use std::process::Command;

        const {
            assert!(!crate::LIVE_SUPERVISION_ENABLED);
            assert!(!crate::PRODUCTION_READY);
        }
        let address = PathBuf::from(std::env::var_os("E28_PERSISTENT_SENSOR_SOCKET").unwrap());
        let output = PathBuf::from(std::env::var_os("E28_PERSISTENT_JOURNAL_DIR").unwrap());
        let receipt = PathBuf::from(std::env::var_os("E28_NUMERIC_RECEIPT").unwrap());
        assert!(address.is_absolute() && output.is_absolute() && receipt.is_absolute());
        assert_eq!(fs::read_dir(&output).unwrap().count(), 0);
        assert!(!receipt.exists());
        let mut sensor = ThermalStream::new(UnixStream::connect(address).unwrap()).unwrap();
        sensor
            .warmup(Instant::now() + Duration::from_secs(5))
            .unwrap();
        let clock = OwnerClock(Instant::now());
        let mut policy = Policy::e28_host();
        policy.total_ms = 8_000;
        policy.binding.session_id = "e28-managed-cpu-numeric-qualification".to_owned();
        policy.binding.fixture_id = "e28-ternary-first".to_owned();
        policy.binding.output_sha256 = [
            0xc6, 0x84, 0xe8, 0x9b, 0x05, 0xe7, 0x00, 0x67, 0x41, 0x97, 0x8a, 0xaa, 0x98, 0x7b,
            0x4d, 0x88, 0xd0, 0x30, 0x2a, 0xdb, 0x6a, 0x1e, 0x21, 0x72, 0x6b, 0x11, 0x2e, 0xed,
            0x40, 0x13, 0x9e, 0xee,
        ];
        policy.binding.launches = 1;
        let deadline = clock.0 + Duration::from_millis(policy.total_ms);
        let mut collector = NativeCollector::new(
            PersistentSource::new(OwnerJournalSource { output, count: 0 }, sensor),
            deadline,
            180,
        )
        .unwrap();
        let mut cmd = Command::new("/usr/bin/python3");
        cmd.args([
            "-I",
            "-B",
            concat!(
                env!("CARGO_MANIFEST_DIR"),
                "/tools/managed-numerical-relay.py"
            ),
            "--relay",
        ])
        .env("CUDA_VISIBLE_DEVICES", "");
        let mut worker = IpcWorker::new_managed_numerical_fixture(cmd, deadline);
        let report = supervise(&policy, &mut collector, &mut worker, &clock, true);
        let sensor = collector.into_source().into_thermal();
        let gap = sensor.max_gap().as_micros();
        println!("E28_PERSISTENT_NUMERICAL status={:?} samples={} stream_frames={} gap_us={} journal={} started={} grant={} reaped={:?} values={:?} exit={:?} elapsed_ms={}",
            report.status,report.thermal_samples_c.len(),sensor.observations(),gap,report.journal_witness,report.worker_started,report.launch_permission_issued,
            report.worker_reaped,worker.verified_values(),worker.reaped_exit_code(),clock.now_ms());
        assert_eq!(report.status, Status::CandidateNumericalPassNotQualified);
        assert!(report.journal_witness && report.worker_started && report.launch_permission_issued);
        assert_eq!(worker.verified_values(), Some(&[157_i64, 40][..]));
        assert_eq!(worker.reaped_exit_code(), Some(0));
        assert_eq!(report.worker_reaped, Some(true));
        assert!(
            !report.requires_owner_recovery
                && !report.automatic_retry_allowed
                && !report.production_ready
        );
        assert!((1..=200_000).contains(&gap));
        assert!(receipt.is_file());
        drop(sensor);
        println!("E28_PERSISTENT_NUMERICAL_CPU_PASS_NO_COMPUTE");
    }

    #[cfg(target_os = "linux")]
    #[test]
    #[ignore = "owner-authorized Stage 1 separately pinned GPU worker"]
    fn owner_persistent_gpu_stage1() {
        use super::NativeCollector;
        use crate::thermal_stream::{PersistentSource, ThermalStream};
        use crate::{supervise, MonoClock, Policy, Status, Worker};
        use std::fs;
        use std::os::unix::net::UnixStream;
        use std::path::PathBuf;

        const {
            assert!(!crate::LIVE_SUPERVISION_ENABLED);
            assert!(!crate::PRODUCTION_READY);
        }
        let session = std::env::var("E28_STAGE1_RUN").unwrap();
        let full = session == "e28-gold-stage1-full-guarded-v1";
        let guarded = full || session == "e28-gold-stage1-inline-guarded-v1";
        assert!(guarded || session == "e28-gold-stage1-20261227");
        let rehearsal = std::env::var("E28_STAGE1_REHEARSAL").as_deref() == Ok("cpu-only");
        let fixture = std::env::var("E28_STAGE1_FIXTURE").unwrap();
        assert!(
            !rehearsal
                || if full {
                    fixture == "s1-k1-all-pentary"
                } else if guarded {
                    fixture == "g3-batched-ternary"
                } else {
                    fixture == "e28-ternary-first"
                }
        );
        let address = PathBuf::from(std::env::var_os("E28_PERSISTENT_SENSOR_SOCKET").unwrap());
        let output = PathBuf::from(std::env::var_os("E28_PERSISTENT_JOURNAL_DIR").unwrap());
        let receipt = PathBuf::from(std::env::var_os("E28_NUMERIC_RECEIPT").unwrap());
        assert!(address.is_absolute() && output.is_absolute() && receipt.is_absolute());
        assert_eq!(fs::read_dir(&output).unwrap().count(), 0);
        assert!(!receipt.exists());
        let mut journal = OwnerJournalSource { output, count: 0 };
        let initial = if guarded {
            Some(
                preanchor(&mut journal, Instant::now() + Duration::from_millis(180))
                    .expect("pre-warmup journal anchor"),
            )
        } else {
            None
        };
        let mut sensor = ThermalStream::new_pull(UnixStream::connect(address).unwrap()).unwrap();
        sensor
            .warmup(Instant::now() + Duration::from_secs(5))
            .unwrap();
        let clock = OwnerClock(Instant::now());
        let mut policy = Policy::e28_host();
        policy.total_ms = 8_000;
        policy.binding.session_id = if rehearsal && !guarded {
            "e28-managed-cpu-numeric-qualification"
        } else {
            session.as_str()
        }
        .to_owned();
        policy.binding.fixture_id.clone_from(&fixture);
        let (digest, expected) = stage1_expected(&fixture, guarded, full);
        policy.binding.output_sha256 = digest;
        policy.binding.launches = 1;
        let deadline = clock.0 + Duration::from_millis(policy.total_ms);
        let source = if guarded {
            PersistentSource::with_initial_sample(journal, sensor)
        } else {
            PersistentSource::new(journal, sensor)
        };
        let mut collector = NativeCollector::new(source, deadline, 180).unwrap();
        if let Some((boot, chain, captured)) = initial {
            assert!(
                captured.elapsed() <= Duration::from_secs(5),
                "pre-warmup anchor expired"
            );
            collector.boot = Some(boot);
            collector.chain = Some(chain);
        }
        let mut worker = stage1_worker(guarded, full, rehearsal, deadline);
        let report = supervise(&policy, &mut collector, &mut worker, &clock, true);
        let sensor = collector.into_source().into_thermal();
        let gap = sensor.max_gap().as_micros();
        println!("E28_GPU_STAGE1 status={:?} samples={} stream_frames={} gap_us={} journal={} started={} grant={} reaped={:?} values={:?} exit={:?} elapsed_ms={}",
            report.status,report.thermal_samples_c.len(),sensor.observations(),gap,report.journal_witness,report.worker_started,report.launch_permission_issued,
            report.worker_reaped,worker.verified_values(),worker.reaped_exit_code(),clock.now_ms());
        assert_eq!(report.status, Status::CandidateNumericalPassNotQualified);
        assert!(report.journal_witness && report.worker_started && report.launch_permission_issued);
        assert_eq!(worker.verified_values(), Some(expected));
        assert_eq!(worker.reaped_exit_code(), Some(0));
        assert_eq!(report.worker_reaped, Some(true));
        assert!(
            !report.requires_owner_recovery
                && !report.automatic_retry_allowed
                && !report.production_ready
        );
        assert!((1..=200_000).contains(&gap));
        assert!(receipt.is_file());
        drop(sensor);
        println!("E28_GPU_STAGE1_CASE_SUPERVISOR_PASS");
    }

    #[cfg(target_os = "linux")]
    #[test]
    #[ignore = "held Stage2 coordinator-only native policy; no GPU authorization"]
    fn owner_native_stage2_capsule() {
        use super::NativeCollector;
        use crate::thermal_stream::{PersistentSource, ThermalStream};
        use crate::{supervise, MonoClock, Policy, Status, Worker};
        use std::fs;
        use std::os::unix::net::UnixStream;
        use std::path::PathBuf;

        const STAGE2_NATIVE_ENTRY_ENABLED: bool = cfg!(feature = "e28-native-stage2");
        const {
            assert!(!crate::LIVE_SUPERVISION_ENABLED);
            assert!(!crate::PRODUCTION_READY);
        }
        // A separately reviewed native coordinator must enable this gate.
        // In the current candidate no journal, sensor or worker is opened.
        if !STAGE2_NATIVE_ENTRY_ENABLED {
            println!("E28_STAGE2_NATIVE_ENTRY_HELD_NO_GPU");
            return;
        }
        if !native_stage2_coordinator_role() {
            println!("E28_STAGE2_COORDINATOR_ROLE_REQUIRED_NO_GPU");
            return;
        }
        let session = std::env::var("E28_STAGE2_RUN").unwrap();
        let full = session == "e28-gold-stage2-full-held-v1";
        assert!(full || session == "e28-gold-stage2-inline-held-v1");
        let guarded = true;
        let fixture = std::env::var("E28_STAGE2_FIXTURE").unwrap();
        let (digest, expected) = crate::worker_ipc::stage2_case(&fixture, full).unwrap();
        let address = PathBuf::from(std::env::var_os("E28_PERSISTENT_SENSOR_SOCKET").unwrap());
        let output = PathBuf::from(std::env::var_os("E28_PERSISTENT_JOURNAL_DIR").unwrap());
        let receipt = PathBuf::from(std::env::var_os("E28_NUMERIC_RECEIPT").unwrap());
        assert!(address.is_absolute() && output.is_absolute() && receipt.is_absolute());
        assert_eq!(fs::read_dir(&output).unwrap().count(), 0);
        assert!(!receipt.exists());
        let mut journal = OwnerJournalSource { output, count: 0 };
        let initial = if guarded {
            Some(
                preanchor(&mut journal, Instant::now() + Duration::from_millis(180))
                    .expect("pre-warmup journal anchor"),
            )
        } else {
            None
        };
        let mut sensor = ThermalStream::new_pull(UnixStream::connect(address).unwrap()).unwrap();
        sensor
            .warmup(Instant::now() + Duration::from_secs(5))
            .unwrap();
        let clock = OwnerClock(Instant::now());
        let mut policy = Policy::e28_host();
        policy.total_ms = 8_000;
        policy.binding.session_id.clone_from(&session);
        policy.binding.fixture_id.clone_from(&fixture);
        policy.binding.output_sha256 = digest;
        policy.binding.launches = 1;
        let deadline = clock.0 + Duration::from_millis(policy.total_ms);
        let source = if guarded {
            PersistentSource::with_initial_sample(journal, sensor)
        } else {
            PersistentSource::new(journal, sensor)
        };
        let mut collector = NativeCollector::new(source, deadline, 180).unwrap();
        if let Some((boot, chain, captured)) = initial {
            assert!(
                captured.elapsed() <= Duration::from_secs(5),
                "pre-warmup anchor expired"
            );
            collector.boot = Some(boot);
            collector.chain = Some(chain);
        }
        let mut command = std::process::Command::new("/usr/bin/python3");
        command
            .args([
                "-I",
                "-B",
                "/opt/aeqh-native/e28-gpu-capsule/stage2-private-worker-relay.py",
                if full {
                    "--full-relay"
                } else {
                    "--guarded-relay"
                },
            ])
            .env("CUDA_VISIBLE_DEVICES", "");
        let mut worker = crate::worker_ipc::IpcWorker::new_stage2_fixture(command, deadline, full);
        let report = supervise(&policy, &mut collector, &mut worker, &clock, true);
        let sensor = collector.into_source().into_thermal();
        let gap = sensor.max_gap().as_micros();
        println!("E28_GPU_STAGE2 status={:?} samples={} stream_frames={} gap_us={} journal={} started={} grant={} reaped={:?} values={:?} exit={:?} elapsed_ms={}",
            report.status,report.thermal_samples_c.len(),sensor.observations(),gap,report.journal_witness,report.worker_started,report.launch_permission_issued,
            report.worker_reaped,worker.verified_values(),worker.reaped_exit_code(),clock.now_ms());
        assert_eq!(report.status, Status::CandidateNumericalPassNotQualified);
        assert!(report.journal_witness && report.worker_started && report.launch_permission_issued);
        assert_eq!(worker.verified_values(), Some(expected));
        assert_eq!(worker.reaped_exit_code(), Some(0));
        assert_eq!(report.worker_reaped, Some(true));
        assert!(
            !report.requires_owner_recovery
                && !report.automatic_retry_allowed
                && !report.production_ready
        );
        assert!((1..=200_000).contains(&gap));
        assert!(receipt.is_file());
        drop(sensor);
        println!("E28_GPU_STAGE2_CASE_SUPERVISOR_PASS");
    }

    #[cfg(target_os = "linux")]
    fn native_stage2_coordinator_role() -> bool {
        std::fs::read_to_string("/proc/self/status").is_ok_and(|status| {
            status
                .lines()
                .find_map(|line| line.strip_prefix("Uid:"))
                .is_some_and(|uids| uids.split_whitespace().collect::<Vec<_>>() == ["989"; 4])
        }) && std::fs::read_to_string("/proc/self/cgroup").is_ok_and(|group| {
            group
                .strip_prefix("0::/system.slice/")
                .and_then(|v| v.strip_suffix('\n'))
                .and_then(|v| v.rsplit('/').next())
                .is_some_and(|unit| {
                    unit.starts_with("aeqh-e28-gpu-coordinator@") && unit.ends_with(".service")
                })
        }) && std::env::var("INVOCATION_ID").is_ok_and(|v| {
            v.len() == 32
                && v != "00000000000000000000000000000000"
                && v.bytes()
                    .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        })
    }

    #[cfg(target_os = "linux")]
    fn stage1_worker(
        guarded: bool,
        full: bool,
        rehearsal: bool,
        deadline: Instant,
    ) -> crate::worker_ipc::IpcWorker {
        use crate::worker_ipc::IpcWorker;
        use std::process::Command;
        let mut cmd = Command::new("/usr/bin/python3");
        cmd.args([
            "-I",
            "-B",
            if rehearsal {
                concat!(
                    env!("CARGO_MANIFEST_DIR"),
                    "/tools/managed-numerical-relay.py"
                )
            } else {
                concat!(env!("CARGO_MANIFEST_DIR"), "/tools/stage1-managed-relay.py")
            },
            if full {
                "--full-relay"
            } else if guarded {
                "--guarded-relay"
            } else {
                "--relay"
            },
        ])
        .env("CUDA_VISIBLE_DEVICES", "");
        if full {
            IpcWorker::new_managed_guarded_full(cmd, deadline)
        } else if guarded {
            IpcWorker::new_managed_guarded_inline(cmd, deadline)
        } else {
            IpcWorker::new_managed_numerical_fixture(cmd, deadline)
        }
    }

    // Before even connecting to the native sensor, establish a bounded
    // current-boot journal anchor. The first policy observation rechecks boot
    // and reads an inclusive delta covering warmup, not a later anchor.
    #[cfg(target_os = "linux")]
    fn preanchor(
        source: &mut impl Source,
        deadline: Instant,
    ) -> Result<(String, super::JournalChain, Instant), ProbeError> {
        let mut bounded = |q: &Query| {
            if Instant::now() >= deadline {
                return Err(ProbeError::Unavailable);
            }
            let result = source.query(q, deadline);
            if matches!(result, Err(ProbeError::Cleanup)) {
                return result;
            }
            if Instant::now() >= deadline {
                return Err(ProbeError::Unavailable);
            }
            result
        };
        let boot = super::canonical_boot(&bounded(&Query::Boot)?)?;
        let raw = bounded(&Query::Anchor { boot: boot.clone() })?;
        if super::canonical_boot(&bounded(&Query::Boot)?)? != boot {
            return Err(ProbeError::JournalAccess);
        }
        let (chain, _) = super::JournalChain::start(&boot, &raw)?;
        if Instant::now() >= deadline {
            return Err(ProbeError::Unavailable);
        }
        Ok((boot, chain, Instant::now()))
    }

    #[cfg(target_os = "linux")]
    #[test]
    fn preanchor_checks_boot_and_deadline() {
        struct Fixture {
            changed: bool,
            calls: usize,
        }
        impl Source for Fixture {
            fn query(&mut self, query: &Query, _deadline: Instant) -> Result<Vec<u8>, ProbeError> {
                self.calls += 1;
                match query {
                    Query::Boot => Ok(if self.changed && self.calls == 3 {
                        b"aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa\n".to_vec()
                    } else {
                        b"01234567-89ab-cdef-0123-456789abcdef\n".to_vec()
                    }),
                    Query::Anchor { boot } => Ok(format!(
                        "__CURSOR=s=first
__MONOTONIC_TIMESTAMP=1
_BOOT_ID={boot}
_TRANSPORT=kernel
MESSAGE=anchor

"
                    )
                    .into_bytes()),
                    _ => panic!("unexpected source query"),
                }
            }
        }
        let mut source = Fixture {
            changed: false,
            calls: 0,
        };
        let (_, chain, _) =
            preanchor(&mut source, Instant::now() + Duration::from_millis(180)).unwrap();
        assert_eq!(chain.cursor(), "s=first");
        assert_eq!(source.calls, 3);
        let mut source = Fixture {
            changed: true,
            calls: 0,
        };
        assert!(matches!(
            preanchor(&mut source, Instant::now() + Duration::from_millis(180)),
            Err(ProbeError::JournalAccess)
        ));
        let mut source = Fixture {
            changed: false,
            calls: 0,
        };
        assert!(matches!(
            preanchor(&mut source, Instant::now()),
            Err(ProbeError::Unavailable)
        ));
        assert_eq!(source.calls, 0);
    }

    #[cfg(target_os = "linux")]
    fn stage1_expected(fixture: &str, guarded: bool, full: bool) -> ([u8; 32], &'static [i64]) {
        if full {
            return crate::worker_ipc::guarded_full_case(fixture).expect("full fixture refused");
        }
        let allowed = guarded || matches!(fixture, "e28-ternary-first" | "e28-pentary-extreme");
        assert!(allowed, "stage1 fixture refused");
        crate::worker_ipc::guarded_inline_case(fixture).expect("stage1 fixture refused")
    }

    #[test]
    fn query_plan_is_fixed_and_inclusive() {
        let q = Query::Delta {
            boot: "0123456789abcdef0123456789abcdef".to_owned(),
            cursor: "s=a;i=b".to_owned(),
        };
        let c = q.command();
        assert_eq!(c.get_program(), "/usr/bin/journalctl");
        let args: Vec<_> = c.get_args().collect();
        assert_eq!(
            args,
            [
                "--system",
                "--dmesg",
                "--no-pager",
                "--output=export",
                "--output-fields=_TRANSPORT,MESSAGE",
                "--boot=0123456789abcdef0123456789abcdef",
                "--lines=all",
                "--cursor=s=a;i=b"
            ]
        );
        assert_eq!(
            Query::Thermal.command().get_program(),
            "/usr/bin/nvidia-smi"
        );
        assert_eq!(Query::Boot.command().get_program(), "/usr/bin/cat");
    }
}
