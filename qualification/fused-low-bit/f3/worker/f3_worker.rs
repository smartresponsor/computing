//! Statically held F3 worker. Exact E29 five-frame cold/warm wire.
#![forbid(unsafe_code)]
use computing_ptx_sm75::{
    encode_pair_frames, measure_f3_pair, F3Loader, Fixture, PairBinding, PairOuterTiming,
    PreparedF3, PtxLoader, F3_LIVE_ENABLED,
};
use std::{
    io::{self, BufRead, Read, Write},
    time::Instant,
};
#[path = "f3-worker/registry.rs"]
mod registry;
const MANIFEST: &str = include_str!("f3-worker/manifest-pin.txt");
const PCI: &str = "00000000:01:00.0";
struct Job<'a> {
    case: Fixture,
    nonce: &'a str,
    worker: &'a str,
    supervisor: &'a str,
}
fn hex(s: &str, len: usize) -> bool {
    s.len() == len
        && s.bytes().any(|b| b != b'0')
        && s.bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}
impl<'a> Job<'a> {
    fn parse(raw: &'a [u8]) -> Result<Self, &'static str> {
        let text = std::str::from_utf8(raw)
            .map_err(|_| "UTF8")?
            .strip_suffix('\n')
            .ok_or("LINE")?;
        let fields: Vec<_> = text.split(' ').collect();
        if fields.len() != 11
            || fields[0] != "JOB29"
            || fields[4] != MANIFEST
            || fields[9] != PCI
            || fields[10] != "2"
            || !hex(fields[2], 32)
            || [fields[3], fields[5], fields[6], fields[7], fields[8]]
                .iter()
                .any(|v| !hex(v, 64))
        {
            return Err("F3_JOB_BINDING");
        }
        let case = *registry::CASES
            .iter()
            .find(|c| c.id == fields[1])
            .ok_or("F3_CASE")?;
        if (case.packed_sha, case.x_sha, case.y_sha) != (fields[6], fields[7], fields[8]) {
            return Err("F3_DIGEST");
        }
        Ok(Self {
            case,
            nonce: fields[2],
            worker: fields[3],
            supervisor: fields[5],
        })
    }
    fn binding(&self) -> PairBinding<'_> {
        PairBinding {
            case_id: self.case.id,
            campaign_nonce: self.nonce,
            worker_sha256: self.worker,
            manifest_sha256: MANIFEST,
            supervisor_sha256: self.supervisor,
            packed_sha256: self.case.packed_sha,
            x_sha256: self.case.x_sha,
            y_sha256: self.case.y_sha,
            pci: PCI,
        }
    }
}
fn frame(input: &mut impl BufRead) -> Result<Vec<u8>, &'static str> {
    let mut raw = Vec::new();
    input
        .take(513)
        .read_until(b'\n', &mut raw)
        .map_err(|_| "F3_READ")?;
    if raw.len() > 512 || !raw.ends_with(b"\n") {
        return Err("F3_FRAME");
    }
    Ok(raw)
}
fn ns(t: Instant) -> Result<u64, &'static str> {
    let n = u64::try_from(t.elapsed().as_nanos()).map_err(|_| "F3_CLOCK")?;
    if n == 0 || n > 5_000_000_000 {
        Err("F3_DEADLINE")
    } else {
        Ok(n)
    }
}
fn serve(
    input: &mut impl BufRead,
    out: &mut impl Write,
    run: impl FnOnce(&Job<'_>, &PreparedF3, u64) -> Result<[String; 5], &'static str>,
) -> Result<(), &'static str> {
    let raw = frame(input)?;
    let job = Job::parse(&raw)?;
    let start = Instant::now();
    let prepared = PreparedF3::new(job.case)?;
    let prepare_ns = ns(start)?;
    out.write_all(b"READY\n")
        .and_then(|()| out.flush())
        .map_err(|_| "F3_READY")?;
    if frame(input)? != b"GO\n" || !input.fill_buf().map_err(|_| "F3_HALF_CLOSE")?.is_empty() {
        return Err("F3_NO_GO");
    }
    for r in run(&job, &prepared, prepare_ns)? {
        out.write_all(r.as_bytes()).map_err(|_| "F3_RESULT")?;
    }
    out.flush().map_err(|_| "F3_RESULT")
}
fn run(
    job: &Job<'_>,
    input: &PreparedF3,
    host_prepare_ns: u64,
) -> Result<[String; 5], &'static str> {
    let start = Instant::now();
    let loader = F3Loader::open(input).map_err(|_| "F3_OPEN")?;
    let context_init_ns = match ns(start) {
        Ok(n) => n,
        Err(e) => {
            loader.close().map_err(|_| "F3_CLOSE")?;
            return Err(e);
        }
    };
    let pair = measure_f3_pair(loader, input)?;
    let pair_wall_ns = host_prepare_ns.checked_add(ns(start)?).ok_or("F3_WALL")?;
    encode_pair_frames(
        &pair,
        &job.binding(),
        PairOuterTiming {
            host_prepare_ns,
            context_init_ns,
            pair_wall_ns,
        },
    )
}
fn main() {
    if !F3_LIVE_ENABLED
        || !std::env::args().skip(1).eq(["--f3-native-pair-candidate"])
        || !PtxLoader::e28_native_stage2_role_context()
    {
        eprintln!("F3_LIVE_HOLD");
        std::process::exit(78);
    }
    if let Err(e) = serve(&mut io::stdin().lock(), &mut io::stdout().lock(), run) {
        eprintln!("{e}");
        std::process::exit(1);
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::Cell;
    fn job(c: Fixture) -> String {
        format!(
            "JOB29 {} {} {} {MANIFEST} {} {} {} {} {PCI} 2\n",
            c.id,
            "1".repeat(32),
            "2".repeat(64),
            "3".repeat(64),
            c.packed_sha,
            c.x_sha,
            c.y_sha
        )
    }
    #[test]
    fn all_registry_exact() {
        assert_eq!(registry::CASES.len(), 16);
        for c in registry::CASES {
            assert!(PreparedF3::new(*c).is_ok(), "{}", c.id);
            assert!(Job::parse(job(*c).as_bytes()).is_ok());
        }
    }
    #[test]
    fn invalid_job_and_no_go() {
        let c = registry::CASES[0];
        let j = job(c);
        let called = Cell::new(0);
        for (input, ready) in [
            (j.replace(c.id, "missing"), false),
            (j.replace(c.packed_sha, &"a".repeat(64)), false),
            (j.replace(MANIFEST, &"b".repeat(64)), false),
            (j.replace(PCI, "00000000:02:00.0"), false),
            (j.replace(" 2\n", " 3\n"), false),
            (format!("{j}NO\n"), true),
            (j.clone(), true),
            (format!("{j}GO\nextra\n"), true),
            ("A".repeat(514), false),
        ] {
            let mut out = Vec::new();
            assert!(serve(
                &mut io::Cursor::new(input.as_bytes()),
                &mut out,
                |_, _, _| {
                    called.set(called.get() + 1);
                    Err("unexpected")
                }
            )
            .is_err());
            assert_eq!(out, b"READY\n".get(..if ready { 6 } else { 0 }).unwrap());
        }
        assert_eq!(called.get(), 0);
        let mut out = Vec::new();
        let input = format!("{j}GO\n");
        assert!(serve(
            &mut io::Cursor::new(input.as_bytes()),
            &mut out,
            |_, _, _| {
                called.set(1);
                Err("synthetic stop")
            }
        )
        .is_err());
        assert_eq!(out, b"READY\n");
        assert_eq!(called.get(), 1);
    }
    #[test]
    fn pre_gpu_pin_failures() {
        let c = registry::CASES[0];
        for f in [
            Fixture { m: 1, ..c },
            Fixture { arm: 9, ..c },
            Fixture { weight: &[], ..c },
            Fixture { w_sha: "bad", ..c },
            Fixture { s_sha: "bad", ..c },
            Fixture {
                packed_sha: "bad",
                ..c
            },
            Fixture { x_sha: "bad", ..c },
            Fixture { y_sha: "bad", ..c },
        ] {
            assert!(PreparedF3::new(f).is_err());
        }
    }
}
