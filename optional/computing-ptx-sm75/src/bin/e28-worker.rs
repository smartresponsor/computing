//! E28 fixed-fixture worker. No live activation is possible with the current holds.
#![forbid(unsafe_code)]

use computing_oracle::backend::{
    execute, prepare_pentary, prepare_ternary, sha256, BackendId, ExecuteRequest, PreparedWeights,
};
use computing_oracle::{Error, Pentary, Ternary};
use computing_ptx_sm75::{PtxLoader, LIVE_QUALIFICATION_ENABLED, PRODUCTION_READY};
use std::io::{self, BufRead, Read, Write};

const PCI: &str = "00000000:01:00.0";
const FRAME_MAX: u64 = 512;

#[derive(Clone, Copy)]
enum Fixture {
    Ternary,
    Pentary,
}

impl Fixture {
    fn parse(id: &str) -> Option<Self> {
        match id {
            "e28-ternary-first" => Some(Self::Ternary),
            "e28-pentary-extreme" => Some(Self::Pentary),
            _ => None,
        }
    }

    fn expected(self) -> &'static [i64] {
        match self {
            Self::Ternary => &[157, 40],
            Self::Pentary => &[506],
        }
    }

    fn activations(self) -> &'static [i8] {
        match self {
            Self::Ternary => &[10, -20, 30, 127],
            Self::Pentary => &[-128, 127, -1, 1],
        }
    }

    fn prepare(self) -> Result<PreparedWeights, Error> {
        match self {
            Self::Ternary => {
                let weights = [1, -1, 0, 1, -1, -1, 1, 0]
                    .into_iter()
                    .map(Ternary::try_from)
                    .collect::<Result<Vec<_>, _>>()?;
                prepare_ternary(&weights, 2, 4)
            }
            Self::Pentary => {
                let weights = [-2, 2, 2, -2]
                    .into_iter()
                    .map(Pentary::try_from)
                    .collect::<Result<Vec<_>, _>>()?;
                prepare_pentary(&weights, 1, 4)
            }
        }
    }
}

fn output_hash(output: &[i64]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let bytes: Vec<u8> = output
        .iter()
        .flat_map(|value| value.to_le_bytes())
        .collect();
    let mut result = String::with_capacity(64);
    for b in sha256(&bytes) {
        result.push(char::from(HEX[usize::from(b >> 4)]));
        result.push(char::from(HEX[usize::from(b & 15)]));
    }
    result
}

struct Job {
    binding: String,
    fixture: Fixture,
}

impl Job {
    fn parse(frame: &[u8]) -> Result<Self, &'static str> {
        let text = std::str::from_utf8(frame).map_err(|_| "INVALID_UTF8")?;
        let body = text
            .strip_prefix("JOB ")
            .and_then(|v| v.strip_suffix('\n'))
            .ok_or("INVALID_JOB")?;
        let fields: Vec<_> = body.split(' ').collect();
        if fields.len() != 5
            || fields[0].is_empty()
            || fields[0].len() > 80
            || !fields[0]
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b":._-".contains(&b))
            || fields[2] != PCI
            || fields[4] != "1"
        {
            return Err("INVALID_JOB_BINDING");
        }
        let fixture = Fixture::parse(fields[1]).ok_or("UNKNOWN_FIXTURE")?;
        if fields[3] != output_hash(fixture.expected()) {
            return Err("EXPECTED_OUTPUT_HASH_MISMATCH");
        }
        Ok(Self {
            binding: body.to_owned(),
            fixture,
        })
    }
}

struct Completed {
    output: Vec<i64>,
    launches: u32,
    live_bytes: u64,
}

fn read_frame(input: &mut impl BufRead) -> Result<Vec<u8>, &'static str> {
    let mut frame = Vec::new();
    input
        .take(FRAME_MAX + 1)
        .read_until(b'\n', &mut frame)
        .map_err(|_| "READ_FAILED")?;
    if frame.len() > usize::try_from(FRAME_MAX).expect("small frame limit")
        || !frame.ends_with(b"\n")
    {
        return Err("FRAME_INVALID");
    }
    Ok(frame)
}

fn serve(
    input: &mut impl BufRead,
    output: &mut impl Write,
    enabled: bool,
    run: impl FnOnce(Fixture) -> Result<Completed, &'static str>,
) -> Result<(), &'static str> {
    if !enabled {
        return Err("LIVE_QUALIFICATION_DISABLED");
    }
    let job = Job::parse(&read_frame(input)?)?;
    output
        .write_all(b"READY\n")
        .and_then(|()| output.flush())
        .map_err(|_| "READY_WRITE_FAILED")?;
    if read_frame(input)? != b"GO\n" {
        return Err("LAUNCH_NOT_GRANTED");
    }
    let result = run(job.fixture)?;
    if result.output != job.fixture.expected() || result.launches != 1 || result.live_bytes != 0 {
        return Err("RESULT_OR_CLEANUP_MISMATCH");
    }
    // Preserve actual computed values, not only the expected job hash.
    // The independent managed supervisor must validate this exact frame.
    let values = result
        .output
        .iter()
        .map(ToString::to_string)
        .collect::<Vec<_>>()
        .join(" ");
    writeln!(output, "RESULT {} PASS 0 0\nVALUES {values}", job.binding)
        .and_then(|()| output.flush())
        .map_err(|_| "RESULT_WRITE_FAILED")
}

fn run_cuda(fixture: Fixture) -> Result<Completed, &'static str> {
    let prepared = fixture.prepare().map_err(|_| "FIXTURE_PREPARE_FAILED")?;
    // Independent scalar CPU oracle must agree with the fixed expected values.
    let cpu = execute(
        ExecuteRequest {
            backend: BackendId::CpuOracle,
            cpu_fallback: false,
            activations: fixture.activations(),
            batch: 1,
            prepared: &prepared,
        },
        None,
    )
    .map_err(|_| "CPU_ORACLE_FAILED")?;
    if cpu.y != fixture.expected() || cpu.gpu_output_attached {
        return Err("CPU_ORACLE_MISMATCH");
    }
    // No CUDA context or library access before the external GO.
    #[cfg(not(feature = "e28-owner-stage1"))]
    let loader = PtxLoader::open_e28_gold().map_err(|_| "GPU_OPEN_FAILED")?;
    #[cfg(feature = "e28-owner-stage1")]
    let loader = PtxLoader::open_e28_owner_stage1().map_err(|_| "GPU_OPEN_FAILED")?;
    let result = execute(
        ExecuteRequest {
            backend: BackendId::PtxPackedSm75V1,
            cpu_fallback: false,
            activations: fixture.activations(),
            batch: 1,
            prepared: &prepared,
        },
        Some(&loader),
    );
    // Attempt explicit memory and context cleanup on both success and failure.
    let released = loader.release_weights();
    let launches = loader.launches();
    let live_bytes = loader.live_bytes();
    let closed = loader.close();
    released.map_err(|_| "GPU_RELEASE_FAILED")?;
    closed.map_err(|_| "GPU_CLOSE_FAILED")?;
    let actual = result.map_err(|_| "GPU_EXECUTION_FAILED")?;
    if actual.backend_id != BackendId::PtxPackedSm75V1
        || !actual.gpu_output_attached
        || actual.y != cpu.y
    {
        return Err("GPU_RESULT_MISMATCH");
    }
    Ok(Completed {
        output: actual.y,
        launches,
        live_bytes,
    })
}

#[cfg(feature = "e28-owner-stage1")]
fn serve_owner_stage1(
    input: &mut impl BufRead,
    output: &mut impl Write,
    run: impl FnOnce(Fixture) -> Result<Completed, &'static str>,
) -> Result<(), &'static str> {
    let frame = read_frame(input)?;
    let job = Job::parse(&frame)?;
    if !job.binding.starts_with("e28-gold-stage1-20261227 ") {
        return Err("OWNER_STAGE1_SESSION_MISMATCH");
    }
    // Replay only this validated first frame; READY/GO and actual values are
    // handled by the existing protocol. No driver access until exact GO.
    let mut replay = io::Cursor::new(frame).chain(input);
    serve(&mut replay, output, true, run)
}

fn main() {
    const {
        assert!(!LIVE_QUALIFICATION_ENABLED);
        assert!(!PRODUCTION_READY);
    }
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    #[cfg(not(feature = "e28-owner-stage1"))]
    let result = serve(
        &mut input,
        &mut output,
        LIVE_QUALIFICATION_ENABLED,
        run_cuda,
    );
    #[cfg(feature = "e28-owner-stage1")]
    let result = if std::env::args()
        .skip(1)
        .eq(["--e28-stage1-owner-candidate"])
    {
        serve_owner_stage1(&mut input, &mut output, run_cuda)
    } else {
        Err("LIVE_QUALIFICATION_DISABLED")
    };
    if let Err(reason) = result {
        eprintln!("{reason}");
        std::process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::Cell;
    use std::io::Cursor;

    fn job(id: &str, fixture: Fixture) -> String {
        format!(
            "JOB session-1 {id} {PCI} {} 1\n",
            output_hash(fixture.expected())
        )
    }

    fn synthetic(fixture: Fixture) -> Completed {
        Completed {
            output: fixture.expected().to_vec(),
            launches: 1,
            live_bytes: 0,
        }
    }

    #[cfg(feature = "e28-owner-stage1")]
    #[test]
    fn owner_stage1_requires_fixed_session_and_go() {
        let wrong = job("e28-ternary-first", Fixture::Ternary);
        let mut out = Vec::new();
        assert_eq!(
            serve_owner_stage1(
                &mut Cursor::new(format!("{wrong}GO\n")),
                &mut out,
                |_| panic!("backend called")
            ),
            Err("OWNER_STAGE1_SESSION_MISMATCH")
        );
        assert_eq!(out, [] as [u8; 0]);
        let right = wrong.replace("session-1", "e28-gold-stage1-20261227");
        assert!(
            serve_owner_stage1(&mut Cursor::new(right.clone()), &mut out, |_| panic!(
                "backend called"
            ))
            .is_err()
        );
        assert_eq!(out, b"READY\n");
        out.clear();
        serve_owner_stage1(&mut Cursor::new(format!("{right}GO\n")), &mut out, |f| {
            Ok(synthetic(f))
        })
        .unwrap();
        assert!(out.ends_with(b"VALUES 157 40\n"));
    }

    #[test]
    fn hold_refuses_before_input_or_backend() {
        let mut input = Cursor::new(b"not a job");
        let mut out = Vec::new();
        assert_eq!(
            serve(&mut input, &mut out, false, |_| panic!("backend called")),
            Err("LIVE_QUALIFICATION_DISABLED")
        );
        assert_eq!(input.position(), 0);
        assert_eq!(out, [] as [u8; 0]);
    }

    #[test]
    fn fixed_fixtures_match_scalar_oracle_and_wire() {
        for (id, fixture) in [
            ("e28-ternary-first", Fixture::Ternary),
            ("e28-pentary-extreme", Fixture::Pentary),
        ] {
            let prepared = fixture.prepare().unwrap();
            let expected = execute(
                ExecuteRequest {
                    backend: BackendId::CpuOracle,
                    cpu_fallback: false,
                    activations: fixture.activations(),
                    batch: 1,
                    prepared: &prepared,
                },
                None,
            )
            .unwrap();
            assert_eq!(expected.y, fixture.expected());
            let j = job(id, fixture);
            let mut out = Vec::new();
            serve(&mut Cursor::new(format!("{j}GO\n")), &mut out, true, |f| {
                Ok(synthetic(f))
            })
            .unwrap();
            assert_eq!(
                String::from_utf8(out).unwrap(),
                format!(
                    "READY\nRESULT {} PASS 0 0\nVALUES {}\n",
                    &j[4..j.len() - 1],
                    fixture
                        .expected()
                        .iter()
                        .map(ToString::to_string)
                        .collect::<Vec<_>>()
                        .join(" ")
                )
            );
        }
    }

    #[test]
    fn malformed_binding_never_reaches_ready_or_backend() {
        let valid = job("e28-ternary-first", Fixture::Ternary);
        for invalid in [
            valid.replace(PCI, "00000000:02:00.0"),
            valid.replace("e28-ternary-first", "unknown"),
            valid.replace(&output_hash(Fixture::Ternary.expected()), &"0".repeat(64)),
            valid.replace(" 1\n", " 2\n"),
            "x".repeat(513),
            valid.replace("session-1", "session 1"),
        ] {
            let mut out = Vec::new();
            assert!(serve(&mut Cursor::new(invalid), &mut out, true, |_| panic!(
                "backend called"
            ))
            .is_err());
            assert_eq!(out, [] as [u8; 0]);
        }
    }

    #[test]
    fn no_go_never_calls_backend() {
        let j = job("e28-ternary-first", Fixture::Ternary);
        for grant in ["STOP\n", "GO extra\n", ""] {
            let mut out = Vec::new();
            assert!(serve(
                &mut Cursor::new(format!("{j}{grant}")),
                &mut out,
                true,
                |_| panic!("backend called")
            )
            .is_err());
            assert_eq!(out, b"READY\n");
        }
    }

    #[test]
    fn results_require_exact_output_count_and_clean_memory() {
        let j = job("e28-ternary-first", Fixture::Ternary);
        for fault in 0..4 {
            let calls = Cell::new(0);
            let mut out = Vec::new();
            assert!(serve(
                &mut Cursor::new(format!("{j}GO\n")),
                &mut out,
                true,
                |fixture| {
                    calls.set(calls.get() + 1);
                    let mut completed = synthetic(fixture);
                    match fault {
                        0 => completed.output[0] += 1,
                        1 => completed.launches = 2,
                        2 => completed.live_bytes = 1,
                        _ => return Err("CLEANUP_FAILED"),
                    }
                    Ok(completed)
                }
            )
            .is_err());
            assert_eq!(calls.get(), 1);
            assert_eq!(out, b"READY\n");
        }
    }
}
