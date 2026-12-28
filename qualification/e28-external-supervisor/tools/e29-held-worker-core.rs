//! Fixed E29 paired worker entry, callable only by the future separately admitted role.
use computing_oracle::backend::{prepare_pentary, prepare_ternary, sha256, PreparedWeights};
use computing_oracle::{Error, Pentary, Ternary};
use computing_ptx_sm75::{
    encode_pair_frames, measure_prepared_pair, PairBinding, PairInput, PairOuterTiming, PtxLoader,
};
use std::{
    io::{self, BufRead, Read, Write},
    time::Instant,
};
#[path = "registry.rs"]
mod registry;
const MANIFEST: &str = "e0de07f36eb16543e3f4f43b9ca34ff8610c764e99778f376c0e5b269573433a";
const PCI: &str = "00000000:01:00.0";
#[derive(Clone, Copy)]
struct Fixture {
    id: &'static str,
    pentary: bool,
    batch: usize,
    rows: usize,
    cols: usize,
    x: &'static [i8],
    w: &'static [i8],
    y: &'static [i64],
    x_hash: &'static str,
    w_hash: &'static str,
    packed_hash: &'static str,
    y_hash: &'static str,
}
impl Fixture {
    fn prepare(self) -> Result<PreparedWeights, Error> {
        if self.pentary {
            let w = self
                .w
                .iter()
                .copied()
                .map(Pentary::try_from)
                .collect::<Result<Vec<_>, _>>()?;
            prepare_pentary(&w, self.rows, self.cols)
        } else {
            let w = self
                .w
                .iter()
                .copied()
                .map(Ternary::try_from)
                .collect::<Result<Vec<_>, _>>()?;
            prepare_ternary(&w, self.rows, self.cols)
        }
    }
    fn exact(self, p: &PreparedWeights) -> bool {
        let signed_hash = |v: &[i8]| {
            hex(&sha256(
                &v.iter().flat_map(|x| x.to_le_bytes()).collect::<Vec<_>>(),
            ))
        };
        signed_hash(self.x) == self.x_hash
            && signed_hash(self.w) == self.w_hash
            && hex(&p.payload_sha256()) == self.packed_hash
            && hex(&sha256(
                &self
                    .y
                    .iter()
                    .flat_map(|x| x.to_le_bytes())
                    .collect::<Vec<_>>(),
            )) == self.y_hash
    }
}
fn hex(bytes: &[u8]) -> String {
    use std::fmt::Write;
    bytes
        .iter()
        .fold(String::with_capacity(bytes.len() * 2), |mut s, b| {
            write!(s, "{b:02x}").unwrap();
            s
        })
}
fn valid_hex(s: &str, len: usize) -> bool {
    s.len() == len
        && !s.bytes().all(|b| b == b'0')
        && s.bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}
struct Job {
    case: String,
    nonce: String,
    worker: String,
    supervisor: String,
    packed: String,
    x: String,
    y: String,
}
impl Job {
    fn parse(frame: &[u8]) -> Result<Self, &'static str> {
        let text = std::str::from_utf8(frame).map_err(|_| "E29_UTF8")?;
        let fields: Vec<_> = text
            .strip_suffix('\n')
            .ok_or("E29_LINE")?
            .split(' ')
            .collect();
        // JOB29 case nonce worker manifest supervisor packed x y PCI 2
        if fields.len() != 11
            || fields[0] != "JOB29"
            || fields[4] != MANIFEST
            || fields[9] != PCI
            || fields[10] != "2"
            || !valid_hex(fields[2], 32)
            || [fields[3], fields[5], fields[6], fields[7], fields[8]]
                .iter()
                .any(|v| !valid_hex(v, 64))
            || registry::output_hash(fields[1]) != Some(fields[8])
        {
            return Err("E29_JOB_BINDING");
        }
        Ok(Self {
            case: fields[1].into(),
            nonce: fields[2].into(),
            worker: fields[3].into(),
            supervisor: fields[5].into(),
            packed: fields[6].into(),
            x: fields[7].into(),
            y: fields[8].into(),
        })
    }
    fn binding(&self) -> PairBinding<'_> {
        PairBinding {
            case_id: &self.case,
            campaign_nonce: &self.nonce,
            worker_sha256: &self.worker,
            manifest_sha256: MANIFEST,
            supervisor_sha256: &self.supervisor,
            packed_sha256: &self.packed,
            x_sha256: &self.x,
            y_sha256: &self.y,
            pci: PCI,
        }
    }
    fn fixture(&self) -> Result<Fixture, &'static str> {
        let f = registry::fixture(&self.case).ok_or("E29_FIXTURE")?;
        if f.id != self.case
            || f.packed_hash != self.packed
            || f.x_hash != self.x
            || f.y_hash != self.y
        {
            return Err("E29_FIXTURE_HASH");
        }
        Ok(f)
    }
}
fn frame(input: &mut impl BufRead) -> Result<Vec<u8>, &'static str> {
    let mut raw = Vec::new();
    input
        .take(513)
        .read_until(b'\n', &mut raw)
        .map_err(|_| "E29_READ")?;
    if raw.len() > 512 || !raw.ends_with(b"\n") {
        return Err("E29_FRAME");
    }
    Ok(raw)
}
fn serve(
    input: &mut impl BufRead,
    output: &mut impl Write,
    run: impl FnOnce(&Job) -> Result<[String; 5], &'static str>,
) -> Result<(), &'static str> {
    let job = Job::parse(&frame(input)?)?;
    // A malformed case digest must not reach READY or driver open.
    let _ = job.fixture()?;
    output
        .write_all(b"READY\n")
        .and_then(|()| output.flush())
        .map_err(|_| "E29_READY")?;
    if frame(input)? != b"GO\n" {
        return Err("E29_NO_GO");
    }
    for result in run(&job)? {
        output
            .write_all(result.as_bytes())
            .map_err(|_| "E29_RESULT")?;
    }
    output.flush().map_err(|_| "E29_RESULT")
}
fn ns(t: Instant) -> Result<u64, &'static str> {
    let n = u64::try_from(t.elapsed().as_nanos()).map_err(|_| "E29_TIME")?;
    if n == 0 || n > 5_000_000_000 {
        Err("E29_DEADLINE")
    } else {
        Ok(n)
    }
}
fn run(job: &Job) -> Result<[String; 5], &'static str> {
    let f = job.fixture()?;
    let start = Instant::now();
    let p = f.prepare().map_err(|_| "E29_PREPARE")?;
    if !f.exact(&p) {
        return Err("E29_INPUT");
    }
    let host_prepare_ns = ns(start)?;
    let open = Instant::now();
    let loader = PtxLoader::open_e28_native_stage2().map_err(|_| "E29_OPEN")?;
    let context_init_ns = match ns(open) {
        Ok(n) => n,
        Err(e) => {
            loader.close().map_err(|_| "E29_CLOSE")?;
            return Err(e);
        }
    };
    let pair = measure_prepared_pair(
        loader,
        &PairInput {
            prepared: &p,
            activations: f.x,
            batch: f.batch,
            expected: f.y,
        },
    )?;
    let pair_wall_ns = ns(start)?;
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
pub(super) fn entry() -> Result<(), &'static str> {
    if !std::env::args().skip(1).eq(["--e29-native-pair-candidate"])
        || !PtxLoader::e28_native_stage2_role_context()
    {
        return Err("E29_NATIVE_ROLE_REQUIRED");
    }
    serve(&mut io::stdin().lock(), &mut io::stdout().lock(), run)
}
#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::Cell;
    fn job(f: Fixture) -> String {
        format!(
            "JOB29 {} {} {} {MANIFEST} {} {} {} {} {PCI} 2\n",
            f.id,
            "1".repeat(32),
            "2".repeat(64),
            "3".repeat(64),
            f.packed_hash,
            f.x_hash,
            f.y_hash
        )
    }
    #[test]
    fn registry_and_no_go() {
        for id in registry::ids() {
            let f = registry::fixture(id).unwrap();
            let p = f.prepare().unwrap();
            assert!(f.exact(&p));
            let raw = job(f);
            assert!(raw.len() <= 512);
            let called = Cell::new(false);
            let mut out = Vec::new();
            assert!(serve(&mut io::Cursor::new(raw), &mut out, |_| {
                called.set(true);
                Err("UNEXPECTED")
            })
            .is_err());
            assert_eq!(out, b"READY\n");
            assert!(!called.get());
        }
    }
    #[test]
    fn valid_go_calls_injected_runner_and_wrong_binding_never_does() {
        let f = registry::fixture("s3-ternary-1024x1024-b1").unwrap();
        let raw = job(f);
        let called = Cell::new(false);
        let mut out = Vec::new();
        serve(&mut io::Cursor::new(format!("{raw}GO\n")), &mut out, |_| {
            called.set(true);
            Ok(std::array::from_fn(|_| "MOCK\n".into()))
        })
        .unwrap();
        assert!(called.get());
        assert_eq!(out, b"READY\nMOCK\nMOCK\nMOCK\nMOCK\nMOCK\n");
        for bad in [
            raw.replace(f.x_hash, &"9".repeat(64)),
            raw.replace(MANIFEST, &"9".repeat(64)),
            raw.replace(" 2\n", " 1\n"),
            raw.replace(PCI, "bad"),
            raw.replace(&"1".repeat(32), &"0".repeat(32)),
        ] {
            let mut out = Vec::new();
            assert!(serve(
                &mut io::Cursor::new(format!("{bad}GO\n")),
                &mut out,
                |_| panic!("unexpected runner")
            )
            .is_err());
            assert!(out.is_empty());
        }
    }
}
