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
