//! Bounded persistent thermal stream adapter, not an executable admission.
//! The caller owns the independently admitted sensor and its exact cleanup.
use crate::journal::thermal_csv;
use crate::native_collector::{Query, Source};
use crate::{ProbeError, ThermalSample};
use std::io::{ErrorKind, Read, Write};
use std::os::unix::net::UnixStream;
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

const GAP: Duration = Duration::from_millis(200);
const GAP_MS: u64 = 200;
const INITIAL_MAX_AGE_MS: u64 = 100;
const STARTUP: Duration = Duration::from_secs(5);
const MAX_FRAME: usize = 160;

fn leap(year: u64) -> bool {
    year.is_multiple_of(4) && (!year.is_multiple_of(100) || year.is_multiple_of(400))
}

fn month_days(year: u64, month: u64) -> Option<u64> {
    match month {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => Some(31),
        4 | 6 | 9 | 11 => Some(30),
        2 => Some(if leap(year) { 29 } else { 28 }),
        _ => None,
    }
}

fn utc_ms(value: &str) -> Option<u64> {
    let b = value.as_bytes();
    if b.len() != 23 || !value.is_ascii() {
        return None;
    }
    let separators = [
        (4, b'/'),
        (7, b'/'),
        (10, b' '),
        (13, b':'),
        (16, b':'),
        (19, b'.'),
    ];
    if separators.iter().any(|&(i, expected)| b[i] != expected)
        || b.iter()
            .enumerate()
            .any(|(i, c)| !separators.iter().any(|&(j, _)| i == j) && !c.is_ascii_digit())
    {
        return None;
    }
    let y = value[..4].parse::<u64>().ok()?;
    let m = value[5..7].parse::<u64>().ok()?;
    let day = value[8..10].parse::<u64>().ok()?;
    let hour = value[11..13].parse::<u64>().ok()?;
    let min = value[14..16].parse::<u64>().ok()?;
    let sec = value[17..19].parse::<u64>().ok()?;
    let ms = value[20..].parse::<u64>().ok()?;
    if !(1970..=2100).contains(&y)
        || day == 0
        || day > month_days(y, m)?
        || hour > 23
        || min > 59
        || sec > 59
    {
        return None;
    }
    let days_before_year: u64 = (1970..y)
        .map(|year| if leap(year) { 366 } else { 365 })
        .sum();
    let days_before_month: u64 = (1..m).map(|month| month_days(y, month).unwrap_or(0)).sum();
    Some(
        (((days_before_year + days_before_month + day - 1) * 24 + hour) * 3600 + min * 60 + sec)
            * 1000
            + ms,
    )
}

fn decode(
    frame: &[u8],
    now_ms: u64,
    last_ms: Option<u64>,
) -> Result<(u64, ThermalSample), ProbeError> {
    let text = std::str::from_utf8(frame).map_err(|_| ProbeError::Identity)?;
    let (time, csv) = text
        .strip_suffix('\n')
        .ok_or(ProbeError::Identity)?
        .split_once(',')
        .ok_or(ProbeError::Identity)?;
    let timestamp = utc_ms(time).ok_or(ProbeError::Identity)?;
    if timestamp > now_ms.saturating_add(5) || now_ms.saturating_sub(timestamp) > GAP_MS {
        return Err(ProbeError::Unavailable);
    }
    if last_ms.is_some_and(|last| timestamp <= last || timestamp - last > GAP_MS) {
        return Err(ProbeError::Unavailable);
    }
    let sample = thermal_csv(csv.as_bytes())?;
    if sample.pci != "00000000:01:00.0" || sample.compute_cap != "7.5" || sample.temp_c >= 75.0 {
        return Err(ProbeError::Identity);
    }
    Ok((timestamp, sample))
}

fn wall_ms() -> Result<u64, ProbeError> {
    u64::try_from(
        SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map_err(|_| ProbeError::Unavailable)?
            .as_millis(),
    )
    .map_err(|_| ProbeError::Unavailable)
}

/// A single admitted stream. No child process is started or killed here.
/// Any malformed, stale, missing or late frame permanently poisons this stream.
pub struct ThermalStream {
    stream: UnixStream,
    last: Option<(u64, Instant)>,
    initial_temp: Option<f64>,
    poisoned: bool,
    max_gap: Duration,
    observations: usize,
    pull: bool,
    warmup_sample: Option<ThermalSample>,
}

impl ThermalStream {
    /// Wrap a trusted already-connected sensor transport.
    /// # Errors
    /// Fails if nonblocking mode cannot be established.
    pub fn new(stream: UnixStream) -> Result<Self, ProbeError> {
        stream
            .set_nonblocking(true)
            .map_err(|_| ProbeError::Unavailable)?;
        Ok(Self {
            stream,
            last: None,
            initial_temp: None,
            poisoned: false,
            max_gap: Duration::ZERO,
            observations: 0,
            pull: false,
            warmup_sample: None,
        })
    }

    /// Request one fresh frame from a continuously validated sensor relay.
    /// # Errors
    /// Fails if the stream cannot be made nonblocking.
    pub fn new_pull(stream: UnixStream) -> Result<Self, ProbeError> {
        let mut source = Self::new(stream)?;
        source.pull = true;
        Ok(source)
    }

    fn frame(&mut self, deadline: Instant) -> Result<Vec<u8>, ProbeError> {
        if self.pull {
            // One request, one response. Never read a queue of unsolicited samples.
            if Instant::now() >= deadline || self.stream.write(b"S").ok() != Some(1) {
                return Err(ProbeError::Unavailable);
            }
        }
        let mut data = Vec::with_capacity(MAX_FRAME);
        let mut buf = [0_u8; MAX_FRAME + 1];
        loop {
            if Instant::now() >= deadline {
                #[cfg(test)]
                eprintln!("THERMAL_FRAME_DEADLINE");
                return Err(ProbeError::Unavailable);
            }
            match self.stream.read(&mut buf) {
                Ok(0) => return Err(ProbeError::Unavailable),
                Ok(n) => {
                    data.extend_from_slice(&buf[..n]);
                    if data.len() > MAX_FRAME || Instant::now() >= deadline {
                        return Err(ProbeError::Unavailable);
                    }
                    if let Some(i) = data.iter().position(|b| *b == b'\n') {
                        // A batch or partial next frame must not look fresh.
                        if i + 1 != data.len() {
                            #[cfg(test)]
                            eprintln!("THERMAL_BUFFERED_FRAME");
                            return Err(ProbeError::Unavailable);
                        }
                        return Ok(data);
                    }
                }
                Err(e) if e.kind() == ErrorKind::WouldBlock => {
                    thread::sleep(
                        Duration::from_millis(1)
                            .min(deadline.saturating_duration_since(Instant::now())),
                    );
                }
                Err(_) => return Err(ProbeError::Unavailable),
            }
        }
    }

    fn observe(&mut self, deadline: Instant) -> Result<ThermalSample, ProbeError> {
        if self.poisoned {
            return Err(ProbeError::Unavailable);
        }
        self.poisoned = true;
        let deadline = self
            .last
            .map_or(deadline, |(_, last)| deadline.min(last + GAP));
        let frame = self.frame(deadline)?;
        let received = Instant::now();
        let (timestamp, sample) = decode(&frame, wall_ms()?, self.last.map(|x| x.0))?;
        if Instant::now() >= deadline {
            return Err(ProbeError::Unavailable);
        }
        if let Some(initial) = self.initial_temp {
            if sample.temp_c - initial >= 10.0 {
                return Err(ProbeError::Identity);
            }
        } else {
            self.initial_temp = Some(sample.temp_c);
        }
        if let Some((_, last)) = self.last {
            self.max_gap = self.max_gap.max(received.duration_since(last));
        }
        self.last = Some((timestamp, received));
        self.observations += 1;
        self.poisoned = false;
        Ok(sample)
    }

    /// Cold start is separate from the policy session; never longer than 5 s.
    /// # Errors
    /// Refuses repeated warmup or a failed initial observation.
    pub fn warmup(&mut self, deadline: Instant) -> Result<ThermalSample, ProbeError> {
        if self.last.is_some() {
            self.poisoned = true;
            return Err(ProbeError::Unavailable);
        }
        let sample = self.observe(deadline.min(Instant::now() + STARTUP))?;
        self.warmup_sample = Some(sample.clone());
        Ok(sample)
    }

    // The first policy observation may consume the independently validated
    // warmup frame exactly once, only while its actual receive and native
    // timestamps are both fresh. It does not advance last/observations.
    // All later observations require new strictly increasing sensor frames.
    fn take_initial(&mut self, deadline: Instant) -> Result<ThermalSample, ProbeError> {
        if self.poisoned {
            return Err(ProbeError::Unavailable);
        }
        self.poisoned = true;
        let now = Instant::now();
        let wall = wall_ms()?;
        let (timestamp, received) = self.last.ok_or(ProbeError::Unavailable)?;
        let sample = self.warmup_sample.take().ok_or(ProbeError::Unavailable)?;
        if self.observations != 1
            || now >= deadline
            || now.saturating_duration_since(received) > Duration::from_millis(INITIAL_MAX_AGE_MS)
            || timestamp > wall.saturating_add(5)
            || wall.saturating_sub(timestamp) > GAP_MS
        {
            return Err(ProbeError::Unavailable);
        }
        self.poisoned = false;
        Ok(sample)
    }

    /// Consume one new observation before both the cadence and caller deadline.
    /// # Errors
    /// Missing warmup, malformed, buffered, late or stale frames poison the stream.
    pub fn sample(&mut self, deadline: Instant) -> Result<ThermalSample, ProbeError> {
        if self.last.is_none() {
            self.poisoned = true;
            return Err(ProbeError::Unavailable);
        }
        self.warmup_sample = None;
        self.observe(deadline)
    }

    /// Number of fresh accepted frames including warmup.
    #[must_use]
    pub fn observations(&self) -> usize {
        self.observations
    }

    /// Maximum monotonic interval between accepted frames.
    #[must_use]
    pub fn max_gap(&self) -> Duration {
        self.max_gap
    }
}

/// Reuses the existing native journal/boot source, replacing only Thermal.
/// It has no fallback to one-process-per-sample thermal capture.
pub struct PersistentSource<J> {
    journal: J,
    thermal: ThermalStream,
    initial_pending: bool,
}

impl<J: Source> PersistentSource<J> {
    /// Build from an independently admitted, warmed sensor.
    #[must_use]
    pub fn new(journal: J, thermal: ThermalStream) -> Self {
        Self {
            journal,
            thermal,
            initial_pending: false,
        }
    }

    /// Guarded preflight only: consume a validated warmup frame once, within
    /// 100ms of arrival and the existing 200ms native timestamp limit.
    #[must_use]
    pub fn with_initial_sample(journal: J, thermal: ThermalStream) -> Self {
        Self {
            journal,
            thermal,
            initial_pending: true,
        }
    }

    /// Reclaim the owned stream for independent cleanup/receipt.
    #[must_use]
    pub fn into_thermal(self) -> ThermalStream {
        self.thermal
    }
}

impl<J: Source> Source for PersistentSource<J> {
    fn query(&mut self, query: &Query, deadline: Instant) -> Result<Vec<u8>, ProbeError> {
        if matches!(query, Query::Thermal) {
            let s = if self.initial_pending {
                self.initial_pending = false;
                self.thermal.take_initial(deadline)?
            } else {
                self.thermal.sample(deadline)?
            };
            Ok(format!("{}, {}, {}\n", s.pci, s.compute_cap, s.temp_c).into_bytes())
        } else {
            self.journal.query(query, deadline)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;

    const T: &str = "2026/12/26 23:08:42.123";
    fn fixture(t: &str, temp: &str) -> Vec<u8> {
        format!("{t}, 00000000:01:00.0, 7.5, {temp}\n").into_bytes()
    }

    #[test]
    fn utc_calendar_and_freshness_are_strict() {
        assert_eq!(utc_ms("1970/01/01 00:00:00.000"), Some(0));
        assert_eq!(utc_ms("2000/02/29 00:00:00.000"), Some(951_782_400_000));
        assert_eq!(utc_ms("2100/02/29 00:00:00.000"), None);
        assert_eq!(utc_ms("2026/02/30 00:00:00.000"), None);
        assert_eq!(utc_ms("2026/12/26 23:08:42.12x"), None);
        let t = utc_ms(T).unwrap();
        let raw = fixture(T, "59.5");
        assert!(
            (decode(&raw, t + 10, Some(t - 100)).unwrap().1.temp_c - 59.5).abs() < f64::EPSILON
        );
        assert_eq!(decode(&raw, t + 201, None), Err(ProbeError::Unavailable));
        assert_eq!(decode(&raw, t - 6, None), Err(ProbeError::Unavailable));
        assert_eq!(decode(&raw, t, Some(t)), Err(ProbeError::Unavailable));
        assert_eq!(decode(&raw, t, Some(t - 201)), Err(ProbeError::Unavailable));
        assert_eq!(
            decode(&fixture(T, "75"), t, None),
            Err(ProbeError::Identity)
        );
        assert_eq!(
            decode(&fixture(T, "NaN"), t, None),
            Err(ProbeError::Identity)
        );
    }

    #[test]
    fn missing_warmup_buffered_frame_eof_and_timeout_poison() {
        let (a, mut b) = UnixStream::pair().unwrap();
        let mut stream = ThermalStream::new(a).unwrap();
        let deadline = Instant::now() + Duration::from_millis(100);
        assert_eq!(stream.sample(deadline), Err(ProbeError::Unavailable));
        b.write_all(&fixture(T, "59")).unwrap();
        assert_eq!(stream.warmup(deadline), Err(ProbeError::Unavailable));

        let (a, mut b) = UnixStream::pair().unwrap();
        let mut stream = ThermalStream::new(a).unwrap();
        let mut batch = fixture(T, "59");
        batch.extend(fixture(T, "59"));
        b.write_all(&batch).unwrap();
        assert_eq!(stream.warmup(deadline), Err(ProbeError::Unavailable));
        assert_eq!(stream.observations(), 0);

        let (a, b) = UnixStream::pair().unwrap();
        let mut stream = ThermalStream::new(a).unwrap();
        drop(b);
        assert_eq!(stream.warmup(deadline), Err(ProbeError::Unavailable));
        let (a, _b) = UnixStream::pair().unwrap();
        let mut stream = ThermalStream::new(a).unwrap();
        let deadline = Instant::now() + Duration::from_millis(10);
        assert_eq!(stream.warmup(deadline), Err(ProbeError::Unavailable));
        assert_eq!(stream.observations(), 0);
    }
    #[test]
    fn initial_sample_is_single_use_and_strictly_fresh() {
        fn initial(age: u64, timestamp_age: u64) -> (ThermalStream, UnixStream) {
            let (a, b) = UnixStream::pair().unwrap();
            let mut stream = ThermalStream::new_pull(a).unwrap();
            stream.last = Some((
                wall_ms().unwrap() - timestamp_age,
                Instant::now()
                    .checked_sub(Duration::from_millis(age))
                    .unwrap(),
            ));
            stream.initial_temp = Some(59.0);
            stream.observations = 1;
            stream.warmup_sample = Some(ThermalSample {
                pci: "00000000:01:00.0".to_owned(),
                compute_cap: "7.5".to_owned(),
                temp_c: 59.0,
            });
            (stream, b)
        }
        let (mut stream, _peer) = initial(20, 20);
        let previous = stream.last;
        let deadline = Instant::now() + Duration::from_millis(100);
        assert!((stream.take_initial(deadline).unwrap().temp_c - 59.0).abs() < f64::EPSILON);
        assert_eq!(stream.last, previous);
        assert_eq!(stream.observations(), 1);
        assert_eq!(stream.take_initial(deadline), Err(ProbeError::Unavailable));
        assert!(stream.poisoned);
        for (age, timestamp_age) in [(101, 20), (20, 201)] {
            let (mut stream, _peer) = initial(age, timestamp_age);
            assert_eq!(stream.take_initial(deadline), Err(ProbeError::Unavailable));
            assert!(stream.poisoned);
        }
        let (mut stream, _peer) = initial(20, 150);
        assert!(stream.take_initial(deadline).is_ok());
        let (mut stream, _peer) = initial(20, 20);
        assert_eq!(
            stream.take_initial(Instant::now()),
            Err(ProbeError::Unavailable)
        );
        assert!(stream.poisoned);
    }
}
