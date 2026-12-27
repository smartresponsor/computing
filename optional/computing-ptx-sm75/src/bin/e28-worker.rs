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

// Fixed inputs from the independently CPU-qualified E28 matrix v1.
// Manifest SHA256: c206639742e9312dc8063e70b2d12d680a35f98723caa17acb3a86104461ab08.
const E28_TERNARY_FIRST: Fixture = Fixture {
    id: "e28-ternary-first",
    pentary: false,
    batch: 1,
    rows: 2,
    cols: 4,
    x: &[10, -20, 30, 127],
    w: &[1, -1, 0, 1, -1, -1, 1, 0],
    y: &[157, 40],
    x_hash: "e76cf6a198814cac7c012cacd95cbf679207f38f5426ab5206cf15bfa3b9a351",
    w_hash: "f51889ce2125a02c2fb7ffa62e501f5064b58944504e1e6464e439d3fafcec7e",
    packed_hash: "f33d2ee7b06b252fd55042ef9b470d3f6c331fdfc60a2047415b50e75626d52c",
    y_hash: "c684e89b05e7006741978aaa987b4d88d0302adb6a1e21726b112eed40139eee",
};
const E28_PENTARY_EXTREME: Fixture = Fixture {
    id: "e28-pentary-extreme",
    pentary: true,
    batch: 1,
    rows: 1,
    cols: 4,
    x: &[-128, 127, -1, 1],
    w: &[-2, 2, 2, -2],
    y: &[506],
    x_hash: "4a82f1ad667e75f45bb2df3f17afb4895ba697c590a1528cdafa7e94cc3f4da4",
    w_hash: "71961359a6a9844ec4aa94e60fa26011d30e81ae344475709e9398a16b01038b",
    packed_hash: "5f3390b386f637cf4918b7ef154b6094991e387bd7a4170cc63e0ff62ca1cc30",
    y_hash: "99180bbe3268562a380838e870a57c4a17511db7a1a5ac9d37a164735a03bb85",
};
const G3_BATCHED_TERNARY: Fixture = Fixture {
    id: "g3-batched-ternary",
    pentary: false,
    batch: 2,
    rows: 2,
    cols: 3,
    x: &[-128, 127, 0, 5, -6, 7],
    w: &[1, -1, 1, 0, 1, -1],
    y: &[-255, 127, 18, -13],
    x_hash: "949d826ee71ca4eafafdd0a831dd5f5d90207eaa9f37e41ef62b897020c86be3",
    w_hash: "be5c289420a77c8f922cf659bb72a9687307cec3c3f08f58f34ce1f85f9876a7",
    packed_hash: "fdf45c876753474a5ac49a3d2014ef4ca7df1079d135610e092381a186768d4f",
    y_hash: "9514b265ded7f935099d122ab669f44db71954c2825e4e5cd290fc571ef97586",
};
const G4_PENTARY_PARTIAL_0: Fixture = Fixture {
    id: "g4-pentary-partial-0",
    pentary: true,
    batch: 1,
    rows: 1,
    cols: 3,
    x: &[10, -20, 30],
    w: &[2, -1, 0],
    y: &[40],
    x_hash: "461e66a0202500f1a882b0d8200a14c4f50fc836eb4408bc4a59e412443a8eb9",
    w_hash: "33c85d5661a704d2ffb647cb1c85f5350d813047ab867dbd4ba7a6b0f70b71c8",
    packed_hash: "41b805ea7ac014e23556e98bb374702a08344268f92489a02f0880849394a1e4",
    y_hash: "552a4a6608d384327b0410f4da0f5da26e1e983f02e8d6ca1e115cd89bef0829",
};
const G4_PENTARY_PARTIAL_1: Fixture = Fixture {
    id: "g4-pentary-partial-1",
    pentary: true,
    batch: 1,
    rows: 1,
    cols: 3,
    x: &[-128, 127, 1],
    w: &[1, 2, -2],
    y: &[124],
    x_hash: "02c54a11b3103a7747428f73ffbb7295f715da39a22308e942047ff5cbab0383",
    w_hash: "9848540c851c728b31ac1e028905a278b6598c32ae17d810d9d613631ffc9b67",
    packed_hash: "8f11b05da785e43e713d03774c6bd3405d99cd3024af334ffd68db663aa37034",
    y_hash: "4f5075f42d4d19c4cbda4f045e3d82c778d21ee466153b2d2ae97e8c40ea90cc",
};
const G5_TERNARY_POSITIVE: Fixture = Fixture {
    id: "g5-ternary-positive",
    pentary: false,
    batch: 1,
    rows: 1,
    cols: 640,
    x: &[127; 640],
    w: &[1; 640],
    y: &[81280],
    x_hash: "6c06422d0f302d6818bf83ccd39958a54e684c159e51d3a58d90915059d13ca5",
    w_hash: "7f3bb4091ffedda2b27e40b327bf63dee55b4baa318ac4d1252e764286e0c82a",
    packed_hash: "6cf1f6e028f23ae624138dd6846bbdeeff485ff64d97db6388b24bb74b7bef94",
    y_hash: "1afb85f371bcb8d22be96928653600934d8838f6fd4ee3732d4dd5a322b36411",
};
const G5_TERNARY_NEGATIVE: Fixture = Fixture {
    id: "g5-ternary-negative",
    pentary: false,
    batch: 1,
    rows: 1,
    cols: 640,
    x: &[-128; 640],
    w: &[-1; 640],
    y: &[81920],
    x_hash: "404170f40b8b123ac585592f20d0e14261d5e6873a0e19647927b720e6a71a7c",
    w_hash: "19ec806316e644d8865311c13826f0e5ffe27b39af49471137b3fbae4103b44b",
    packed_hash: "38723a2e5e8a17aa7950dc008209944e898f69a7bd10a23c839d341e935fd5ca",
    y_hash: "2432f92b4419e28a86fcca87b5426f3738a26e7e29a5e45f2b7f5237e64c16b3",
};
const G5_PENTARY_NEGATIVE: Fixture = Fixture {
    id: "g5-pentary-negative",
    pentary: true,
    batch: 1,
    rows: 1,
    cols: 320,
    x: &[-128; 320],
    w: &[-2; 320],
    y: &[81920],
    x_hash: "b2450ab43546b570914b418341358fa04a6332e284317434277dff37247b22a8",
    w_hash: "e9fabf7febf240102da8a181ab0f7e1c41e89ae55daf36f341e7d7c9c4595b77",
    packed_hash: "035e4dd154907bf9636c5d851a230d5cc16af75874c4816aa361ca6f4b3b86ac",
    y_hash: "2432f92b4419e28a86fcca87b5426f3738a26e7e29a5e45f2b7f5237e64c16b3",
};
const G6_TERNARY_TAIL: Fixture = Fixture {
    id: "g6-ternary-tail",
    pentary: false,
    batch: 3,
    rows: 5,
    cols: 7,
    x: &[
        -127, -98, -69, -40, -11, 18, 47, -110, -81, -52, -23, 6, 35, 64, -93, -64, -35, -6, 23,
        52, 81,
    ],
    w: &[
        1, 0, -1, 1, -1, 0, 1, 0, 1, 1, -1, 0, -1, 1, -1, 1, 0, 0, 1, -1, -1, 1, -1, 1, 0, -1, 1,
        0, 0, -1, -1, 1, 1, 0, -1,
    ],
    y: &[
        -40, -98, -47, -69, 69, -23, -81, -64, -52, 52, -6, -64, -81, -35, 35,
    ],
    x_hash: "eeab5a755473e9869c42a8c65dd08b8f00eca2925dbdef8532ef6656ef3d3e46",
    w_hash: "f6c66383f75c0bc742a5a831334928c23cd7d7082759b27281069e6a3176dff0",
    packed_hash: "0288f60e2bf4e4fc225929d37cca767bd37dda9c17be417b1e5b853e95a28ebc",
    y_hash: "62bd053895063eb42c8879d71fdd1e4e37cf84cce0b22f3cddc949389b329772",
};
const G7_PENTARY_TAIL: Fixture = Fixture {
    id: "g7-pentary-tail",
    pentary: true,
    batch: 1,
    rows: 2,
    cols: 10,
    x: &[-128, 127, -64, 63, -1, 0, 1, 32, -32, 100],
    w: &[
        2, -2, 1, -1, 0, 2, -2, 1, -1, 2, -1, 1, 2, -2, 2, 0, -1, 1, -2, 0,
    ],
    y: &[-375, 94],
    x_hash: "3d4e15905c527d50a76078e760a21c965235836f2b3b0da59507989753a79bc0",
    w_hash: "8755da0438fd40bd8945072cedec0abc8e7a7d23323aa2b912a803db69779868",
    packed_hash: "f6951e134f3b9d329e15a6c3874ee0596aaf8ec6970a0064bd3d21ca42dc31bb",
    y_hash: "5f6c055c36ccc26e0d809b4d9698e3764b78db45b3a8dce994401e3181a3c354",
};
const G8_ZERO_K: Fixture = Fixture {
    id: "g8-zero-k",
    pentary: false,
    batch: 2,
    rows: 3,
    cols: 0,
    x: &[],
    w: &[],
    y: &[0, 0, 0, 0, 0, 0],
    x_hash: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    w_hash: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    packed_hash: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    y_hash: "17b0761f87b081d5cf10757ccc89f12be355c70e2e29df288b65b30710dcbcd1",
};
const S1_TUPLES_TERNARY_K1: Fixture = Fixture {
    id: "s1-tuples-ternary-k1",
    pentary: false,
    batch: 2,
    rows: 3,
    cols: 1,
    x: &[-128, 127],
    w: &[-1, 0, 1],
    y: &[128, 0, -128, -127, 0, 127],
    x_hash: "e65aceb89baab6ddba7f8ff28bdaf5da68026060445be6ac268c138d9a959b3f",
    w_hash: "942e1e2a66a427b6551732f758bc314f22b9cdec9365a3425c9184de299392b5",
    packed_hash: "3608bca1e44ea6c4d268eb6db02260269892c0b42b86bbf1e77a6fa16c3c9282",
    y_hash: "e0d77e110bed0b81941d61260c3737fd41e7d28ee3f96b9a9b7e6ab2f7a59efe",
};
const S1_TUPLES_PENTARY_K1: Fixture = Fixture {
    id: "s1-tuples-pentary-k1",
    pentary: true,
    batch: 2,
    rows: 5,
    cols: 1,
    x: &[-128, 127],
    w: &[-2, -1, 0, 1, 2],
    y: &[256, 128, 0, -128, -256, -254, -127, 0, 127, 254],
    x_hash: "e65aceb89baab6ddba7f8ff28bdaf5da68026060445be6ac268c138d9a959b3f",
    w_hash: "a53d82484c40d312849c7b8a44fba4cbf177d2ae2cb15279670d039c21021011",
    packed_hash: "1de98c8ae4f85bee3ef3eabd357d9d49c0170ce1c7c1785041b98d082e89af73",
    y_hash: "e6ac75568af555cfe86066b85ae0fc0b64d6247679ef2b4ccee268a20ea41ae2",
};
const FIXTURES: [Fixture; 13] = [
    E28_TERNARY_FIRST,
    E28_PENTARY_EXTREME,
    G3_BATCHED_TERNARY,
    G4_PENTARY_PARTIAL_0,
    G4_PENTARY_PARTIAL_1,
    G5_TERNARY_POSITIVE,
    G5_TERNARY_NEGATIVE,
    G5_PENTARY_NEGATIVE,
    G6_TERNARY_TAIL,
    G7_PENTARY_TAIL,
    G8_ZERO_K,
    S1_TUPLES_TERNARY_K1,
    S1_TUPLES_PENTARY_K1,
];

impl Fixture {
    fn parse(id: &str) -> Option<Self> {
        FIXTURES.iter().copied().find(|fixture| fixture.id == id)
    }

    fn expected(self) -> &'static [i64] {
        self.y
    }

    fn activations(self) -> &'static [i8] {
        self.x
    }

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

    fn exact_input(self, prepared: &PreparedWeights) -> bool {
        fn signed_hash(values: &[i8]) -> String {
            let bytes: Vec<u8> = values
                .iter()
                .flat_map(|value| value.to_le_bytes())
                .collect();
            digest_hex(sha256(&bytes))
        }
        signed_hash(self.x) == self.x_hash
            && signed_hash(self.w) == self.w_hash
            && digest_hex(prepared.payload_sha256()) == self.packed_hash
            && output_hash(self.y) == self.y_hash
    }
}

fn digest_hex(digest: [u8; 32]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut result = String::with_capacity(64);
    for b in digest {
        result.push(char::from(HEX[usize::from(b >> 4)]));
        result.push(char::from(HEX[usize::from(b & 15)]));
    }
    result
}

fn output_hash(output: &[i64]) -> String {
    let bytes: Vec<u8> = output
        .iter()
        .flat_map(|value| value.to_le_bytes())
        .collect();
    digest_hex(sha256(&bytes))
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
        if fields[3] != fixture.y_hash {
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
    guard_checks: u32,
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
    if result.output != job.fixture.expected()
        || result.launches != 1
        || result.live_bytes != 0
        || result.guard_checks != 1
    {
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
    writeln!(
        output,
        "RESULT {} PASS 0 0\nVALUES {values}\nGUARDS {}",
        job.binding, result.guard_checks
    )
    .and_then(|()| output.flush())
    .map_err(|_| "RESULT_WRITE_FAILED")
}

fn run_cuda(fixture: Fixture) -> Result<Completed, &'static str> {
    let prepared = fixture.prepare().map_err(|_| "FIXTURE_PREPARE_FAILED")?;
    if !fixture.exact_input(&prepared) {
        return Err("FIXTURE_DIGEST_MISMATCH");
    }
    // Independent scalar CPU oracle must agree with the fixed expected values.
    let cpu = execute(
        ExecuteRequest {
            backend: BackendId::CpuOracle,
            cpu_fallback: false,
            activations: fixture.activations(),
            batch: fixture.batch,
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
            batch: fixture.batch,
            prepared: &prepared,
        },
        Some(&loader),
    );
    // Attempt explicit memory and context cleanup on both success and failure.
    let released = loader.release_weights();
    let launches = loader.launches();
    let live_bytes = loader.live_bytes();
    let guard_checks = loader.output_guard_checks();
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
        guard_checks,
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
    if !job
        .binding
        .starts_with("e28-gold-stage1-inline-guarded-v1 ")
    {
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
        .eq(["--e28-stage1-inline-guarded-candidate"])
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
            guard_checks: 1,
        }
    }

    #[cfg(feature = "e28-owner-stage1")]
    #[test]
    fn owner_stage1_requires_fixed_session_and_go() {
        let wrong = job("e28-ternary-first", E28_TERNARY_FIRST);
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
        let right = wrong.replace("session-1", "e28-gold-stage1-inline-guarded-v1");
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
        assert!(out.ends_with(b"VALUES 157 40\nGUARDS 1\n"));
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
        for fixture in FIXTURES {
            let id = fixture.id;
            let prepared = fixture.prepare().unwrap();
            assert!(fixture.exact_input(&prepared));
            let expected = execute(
                ExecuteRequest {
                    backend: BackendId::CpuOracle,
                    cpu_fallback: false,
                    activations: fixture.activations(),
                    batch: fixture.batch,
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
                    "READY\nRESULT {} PASS 0 0\nVALUES {}\nGUARDS 1\n",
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
        let valid = job("e28-ternary-first", E28_TERNARY_FIRST);
        for invalid in [
            valid.replace(PCI, "00000000:02:00.0"),
            valid.replace("e28-ternary-first", "unknown"),
            valid.replace(&output_hash(E28_TERNARY_FIRST.expected()), &"0".repeat(64)),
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
        let j = job("e28-ternary-first", E28_TERNARY_FIRST);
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
        let j = job("e28-ternary-first", E28_TERNARY_FIRST);
        for fault in 0..6 {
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
                        3 => completed.guard_checks = 0,
                        4 => completed.guard_checks = 2,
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
