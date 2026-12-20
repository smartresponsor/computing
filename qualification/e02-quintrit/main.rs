//! E02 qualification harness: Quintrit (pinned) vs Computing E01 oracle.
//! Same inputs, exact elementwise comparison. Not part of the Computing library.

use computing_oracle::codec::{pack_ternary, unpack_ternary};
use computing_oracle::{gemm_ternary, Activations, Ternary, TernaryWeights};
use quintrit_core::batch::{gemv_batch_with, BatchJob, BatchKernel};
use quintrit_core::lut::{
    build_activation_lut, build_activation_lut_wide, build_activation_lut_wide_avx512,
    gemv_lut_1xn, gemv_lut_64_wide_1xn_avx512, gemv_lut_64_wide_parallel_avx512,
    gemv_lut_wide_1xn, gemv_lut_wide_parallel, transform_weights_lut,
    transform_weights_lut_64,
};
use quintrit_core::pack::{pack_5trits, pack_matrix, unpack_matrix, BYTE_TO_TRITS};
use std::hint::black_box;
use std::time::Instant;

struct Rng(u64);
impl Rng {
    fn next(&mut self) -> u64 {
        let mut x = self.0;
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        self.0 = x;
        x
    }
    fn i8_full(&mut self) -> i8 {
        (self.next() % 256) as u8 as i8
    }
    fn trit(&mut self, zero_pct: u64) -> i8 {
        if self.next() % 100 < zero_pct {
            0
        } else if self.next() % 2 == 0 {
            -1
        } else {
            1
        }
    }
}

fn oracle(x: &[i8], b: usize, w: &[i8], m: usize, k: usize) -> Vec<i64> {
    let tw: Vec<Ternary> = w.iter().map(|&v| Ternary::try_from(v).unwrap()).collect();
    let acts = Activations::new(x, b, k).unwrap();
    let weights = TernaryWeights::new(&tw, m, k).unwrap();
    gemm_ternary(&acts, &weights).unwrap()
}

fn check(name: &str, got_f32: &[f32], want: &[i64]) -> bool {
    assert_eq!(got_f32.len(), want.len(), "{name} length");
    let mut bad = 0usize;
    let mut first = None;
    for (i, (&g, &w)) in got_f32.iter().zip(want).enumerate() {
        if g.fract() != 0.0 || g as i64 != w {
            bad += 1;
            if first.is_none() {
                first = Some((i, g, w));
            }
        }
    }
    if bad == 0 {
        println!("PASS {name} ({} outputs exact)", want.len());
        true
    } else {
        println!("FAIL {name}: {bad}/{} mismatches, first {first:?}", want.len());
        false
    }
}

/// One exactness case across all Quintrit paths. m must be a multiple of 64.
fn case(name: &str, b: usize, m: usize, k: usize, x: &[i8], w: &[i8]) -> bool {
    let want = oracle(x, b, w, m, k);
    let packed = pack_matrix(w, m, k);
    let tiled32 = transform_weights_lut(&packed, m, k);
    let tiled64 = transform_weights_lut_64(&packed, m, k);
    let mut ok = true;

    // AVX2 wide GEMV, repeated per token (the B>1 path without VNNI batch).
    let mut got = vec![0f32; b * m];
    for t in 0..b {
        let qlut = build_activation_lut_wide(&x[t * k..(t + 1) * k], k);
        gemv_lut_wide_1xn(&tiled32, &qlut, m, k, &mut got[t * m..(t + 1) * m]);
    }
    ok &= check(&format!("{name} avx2-wide-gemv x{b}"), &got, &want);

    // AVX-512 wide GEMV (needs F+BW+VBMI).
    let mut got = vec![0f32; b * m];
    for t in 0..b {
        let qlut = build_activation_lut_wide_avx512(&x[t * k..(t + 1) * k], k);
        gemv_lut_64_wide_1xn_avx512(&tiled64, &qlut, m, k, &mut got[t * m..(t + 1) * m]);
    }
    ok &= check(&format!("{name} avx512-wide-gemv x{b}"), &got, &want);

    // Batched: AVX-512 VNNI kernel and Portable kernel, one call for all tokens.
    for (kernel, label) in [(BatchKernel::Avx512Vnni, "batch-avx512vnni"), (BatchKernel::Portable, "batch-portable")] {
        let mut got = vec![0f32; b * m];
        let job = BatchJob { weights: &tiled64, tile_rows: 64, rows: m, cols: k, acts: x, out: &mut got };
        gemv_batch_with(kernel, vec![job], b, 1);
        ok &= check(&format!("{name} {label} B={b}"), &got, &want);
    }
    ok
}

fn exactness() -> bool {
    let mut ok = true;
    let mut rng = Rng(0x2026_1219_e02);

    // Codec semantics: velurex byte vs Computing base-3 byte, all 243 states.
    let mut same_byte = 0;
    let mut velurex_max = 0u8;
    for s in 0..243i32 {
        let t = [
            (s % 3) as i8 - 1,
            ((s / 3) % 3) as i8 - 1,
            ((s / 9) % 3) as i8 - 1,
            ((s / 27) % 3) as i8 - 1,
            ((s / 81) % 3) as i8 - 1,
        ];
        let vb = pack_5trits(t);
        velurex_max = velurex_max.max(vb);
        assert_eq!(BYTE_TO_TRITS[vb as usize], t, "velurex roundtrip {t:?}");
        let tt: [Ternary; 5] = t.map(|v| Ternary::try_from(v).unwrap());
        let cb = pack_ternary(tt);
        assert_eq!(unpack_ternary(cb).unwrap(), tt);
        if vb == cb {
            same_byte += 1;
        }
    }
    println!(
        "CODEC velurex max byte {velurex_max} (sentinels 251..=255), base3 max 242; identical byte value for {same_byte}/243 states -> formats are NOT byte-compatible"
    );

    for &(b, m, k, zero_pct) in &[
        (1usize, 64usize, 5usize, 33u64),
        (1, 64, 7, 33),
        (1, 64, 33, 33),
        (1, 64, 160, 33),
        (1, 64, 161, 33),
        (1, 128, 640, 33),
        (1, 64, 3072, 90),
        (4, 64, 640, 33),
        (16, 128, 1024, 50),
        (3, 64, 999, 33),
    ] {
        let x: Vec<i8> = (0..b * k).map(|_| rng.i8_full()).collect();
        let w: Vec<i8> = (0..m * k).map(|_| rng.trit(zero_pct)).collect();
        // pack/unpack roundtrip of the planar layout
        let rt = unpack_matrix(&pack_matrix(&w, m, k), m, k);
        assert_eq!(rt, w, "pack roundtrip {m}x{k}");
        ok &= case(&format!("random B={b} M={m} K={k} zero={zero_pct}%"), b, m, k, &x, &w);
    }

    // Extremes.
    let (b, m, k) = (2usize, 64usize, 640usize);
    let w_alt: Vec<i8> = (0..m * k).map(|i| if i % 2 == 0 { 1 } else { -1 }).collect();
    let w_one = vec![1i8; m * k];
    let w_zero = vec![0i8; m * k];
    for (label, x, w) in [
        ("all x=-128, w=+1", vec![-128i8; b * k], w_one.clone()),
        ("all x=127, w=+1", vec![127i8; b * k], w_one.clone()),
        ("x alternating -128/127, w alternating", (0..b * k).map(|i| if i % 2 == 0 { -128 } else { 127 }).collect(), w_alt),
        ("all zero weights", (0..b * k).map(|_| rng.i8_full()).collect(), w_zero),
        ("all zero activations", vec![0i8; b * k], w_one),
    ] {
        ok &= case(label, b, m, k, &x, &w);
    }

    // Non-wide LUT path: table entries saturate to i8, so full-range int8 is
    // out of its exact domain. Demonstrate, do not count as a kernel failure.
    let (m, k) = (64usize, 640usize);
    let x = vec![127i8; k];
    let w = vec![1i8; m * k];
    let want = oracle(&x, 1, &w, m, k);
    let tiled = transform_weights_lut(&pack_matrix(&w, m, k), m, k);
    let qlut = build_activation_lut(&x, k);
    let mut got = vec![0f32; m];
    gemv_lut_1xn(&tiled, &qlut, m, k, &mut got);
    let mismatches = got.iter().zip(&want).filter(|(&g, &w)| g as i64 != w).count();
    println!(
        "INCOMPATIBLE non-wide gemv_lut_1xn at x=127: {mismatches}/{m} outputs differ from oracle (want {}, got {}); exact domain is small activations only, wide path required for full int8",
        want[0], got[0]
    );

    // Parallel drivers (4 threads) and the M=32 AVX2-only tile shape.
    {
        let (m, k) = (256usize, 640usize);
        let x: Vec<i8> = (0..k).map(|_| rng.i8_full()).collect();
        let w: Vec<i8> = (0..m * k).map(|_| rng.trit(33)).collect();
        let want = oracle(&x, 1, &w, m, k);
        let packed = pack_matrix(&w, m, k);
        let mut got = vec![0f32; m];
        gemv_lut_wide_parallel(&transform_weights_lut(&packed, m, k), &build_activation_lut_wide(&x, k), m, k, &mut got, 4);
        ok &= check("parallel avx2-wide 4 threads M=256 K=640", &got, &want);
        let mut got = vec![0f32; m];
        gemv_lut_64_wide_parallel_avx512(&transform_weights_lut_64(&packed, m, k), &build_activation_lut_wide_avx512(&x, k), m, k, &mut got, 4);
        ok &= check("parallel avx512-wide 4 threads M=256 K=640", &got, &want);
        let (m, k) = (32usize, 333usize);
        let x: Vec<i8> = (0..k).map(|_| rng.i8_full()).collect();
        let w: Vec<i8> = (0..m * k).map(|_| rng.trit(33)).collect();
        let want = oracle(&x, 1, &w, m, k);
        let mut got = vec![0f32; m];
        gemv_lut_wide_1xn(&transform_weights_lut(&pack_matrix(&w, m, k), m, k), &build_activation_lut_wide(&x, k), m, k, &mut got);
        ok &= check("avx2-wide M=32 K=333 (avx512/batch64 tile shape incompatible)", &got, &want);
    }

    println!("avx512_supported={} batch_best={:?}", quintrit_core::lut::avx512_supported(), BatchKernel::best());
    ok
}

fn median(mut v: Vec<f64>) -> f64 {
    v.sort_by(|a, b| a.partial_cmp(b).unwrap());
    v[v.len() / 2]
}

fn bench() {
    let mut rng = Rng(0xbeef);
    for &(b, m, k) in &[(1usize, 1024usize, 1024usize), (1, 4096, 4096), (16, 4096, 4096)] {
        let x: Vec<i8> = (0..b * k).map(|_| rng.i8_full()).collect();
        let w: Vec<i8> = (0..m * k).map(|_| rng.trit(33)).collect();
        let packed = pack_matrix(&w, m, k);
        let tiled32 = transform_weights_lut(&packed, m, k);
        let tiled64 = transform_weights_lut_64(&packed, m, k);
        let reps = if m * k * b > 200_000_000 { 7 } else { 21 };
        let run = |label: &str, mut f: Box<dyn FnMut() -> f64>| {
            f(); // warmup
            let times: Vec<f64> = (0..reps).map(|_| {
                let t = Instant::now();
                black_box(f());
                t.elapsed().as_secs_f64() * 1e3
            }).collect();
            let med = median(times.clone());
            let gops = 2.0 * (b * m * k) as f64 / (med / 1e3) / 1e9;
            println!("BENCH B={b} M={m} K={k} {label}: median {med:.3} ms, min {:.3} ms, {gops:.2} dense-equiv GOPS (reps {reps})",
                times.iter().cloned().fold(f64::INFINITY, f64::min));
        };
        // Quintrit AVX2 wide, per token, LUT build included per token.
        run("quintrit avx2-wide (incl LUT build)", Box::new(|| {
            let mut out = vec![0f32; m];
            let mut acc = 0f64;
            for t in 0..b {
                let qlut = build_activation_lut_wide(&x[t * k..(t + 1) * k], k);
                gemv_lut_wide_1xn(&tiled32, &qlut, m, k, &mut out);
                acc += out[0] as f64;
            }
            acc
        }));
        run("quintrit avx512-wide (incl LUT build)", Box::new(|| {
            let mut out = vec![0f32; m];
            let mut acc = 0f64;
            for t in 0..b {
                let qlut = build_activation_lut_wide_avx512(&x[t * k..(t + 1) * k], k);
                gemv_lut_64_wide_1xn_avx512(&tiled64, &qlut, m, k, &mut out);
                acc += out[0] as f64;
            }
            acc
        }));
        if b > 1 {
            run("quintrit batch avx512vnni 1 thread", Box::new(|| {
                let mut out = vec![0f32; b * m];
                let job = BatchJob { weights: &tiled64, tile_rows: 64, rows: m, cols: k, acts: &x, out: &mut out };
                gemv_batch_with(BatchKernel::Avx512Vnni, vec![job], b, 1);
                out[0] as f64
            }));
        }
        run("computing-oracle scalar i64", Box::new(|| oracle(&x, b, &w, m, k)[0] as f64));
    }
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    if args.iter().any(|a| a == "bench") {
        bench();
    } else {
        let ok = exactness();
        println!("EXACTNESS {}", if ok { "ALL PASS" } else { "FAILURES PRESENT" });
        std::process::exit(if ok { 0 } else { 1 });
    }
}
