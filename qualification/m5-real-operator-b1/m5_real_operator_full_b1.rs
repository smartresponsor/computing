//! Same real operator, included activation quantization and FP32 epilogue.
use computing_prototype::{ExecutedBackend, PreparedQuintrit};
use std::{env, fs, path::Path, time::Instant};
#[allow(clippy::many_single_char_names)] // Matrix notation in a bounded research example.
fn main() {
    const B: usize = 1;
    const M: usize = 6912;
    const K: usize = 2560;
    let a: Vec<_> = env::args().collect();
    assert_eq!(a.len(), 2);
    let d = Path::new(&a[1]);
    let w: Vec<i8> = fs::read(d.join("weights.i8"))
        .unwrap()
        .into_iter()
        .map(|v| i8::from_ne_bytes([v]))
        .collect();
    assert_eq!(w.len(), M * K);
    let f32s = |name: &str| {
        let raw = fs::read(d.join(name)).unwrap();
        assert_eq!(raw.len() % 4, 0);
        raw.as_chunks::<4>()
            .0
            .iter()
            .map(|c| f32::from_le_bytes(*c))
            .collect::<Vec<_>>()
    };
    let x = f32s("input.f32le");
    let scales = f32s("scales.f32le");
    let y = fs::read(d.join("upstream.f32le")).unwrap();
    let expected = fs::read(d.join("oracle.i64le")).unwrap();
    let qbytes = fs::read(d.join("activations.i8")).unwrap();
    assert_eq!(x.len(), B * K);
    assert_eq!(scales.len(), B + 1);
    assert_eq!(y.len(), B * M * 4);
    assert_eq!(expected.len(), B * M * 8);
    let start = Instant::now();
    let p = PreparedQuintrit::new(&w, M, K).unwrap();
    println!(
        "PREPARE_NS={} RETAINED_BYTES={}",
        start.elapsed().as_nanos(),
        p.packed_bytes()
    );
    for i in 0..5 {
        let start = Instant::now();
        let mut q = Vec::<i8>::with_capacity(B * K);
        let mut s = Vec::with_capacity(B);
        for row in x.as_chunks::<K>().0 {
            let max = row
                .iter()
                .map(|v| f64::from(v.abs()))
                .fold(0.00001_f64, f64::max);
            // Deliberate IEEE f32 rounding, matching the pinned upstream quantizer.
            #[allow(clippy::cast_possible_truncation)]
            let scale = (127.0 / max) as f32;
            s.push(scale);
            for v in row {
                // Deliberate rounded and bounded conversion to i8.
                #[allow(clippy::cast_possible_truncation)]
                let quantized = (v * scale).round_ties_even().clamp(-128.0, 127.0) as i8;
                q.push(quantized);
            }
        }
        let t1 = start.elapsed();
        let r = p.execute(&q, B).unwrap();
        let t2 = start.elapsed();
        assert_eq!(r.backend, ExecutedBackend::QuintritWideAvx2);
        let mut out = Vec::with_capacity(B * M * 4);
        for (b, chunk) in r.values.as_chunks::<M>().0.iter().enumerate() {
            for v in chunk {
                assert!(v.unsigned_abs() <= 327_680); // 2560 * 128, exactly representable in f32.
                #[allow(clippy::cast_precision_loss)]
                let z = (*v as f32 / s[b]) * scales[0];
                out.extend(z.to_le_bytes());
            }
        }
        let t3 = start.elapsed();
        let actual: Vec<u8> = r.values.iter().flat_map(|v| v.to_le_bytes()).collect();
        assert_eq!(actual, expected);
        assert_eq!(out, y);
        assert_eq!(
            q.iter().map(|v| v.to_ne_bytes()[0]).collect::<Vec<_>>(),
            qbytes
        );
        assert_eq!(s, scales[1..]);
        println!("REAL_QUINTRIT_FULL_OPERATOR_PASS repeat={i} B={B} elements={} quant_ns={} kernel_api_ns={} epilogue_ns={} total_ns={}",r.values.len(),t1.as_nanos(),t2.checked_sub(t1).unwrap().as_nanos(),t3.checked_sub(t2).unwrap().as_nanos(),t3.as_nanos());
        if i == 0 {
            fs::write(d.join("quintrit-scaled.f32le"), out).unwrap();
        }
    }
}
