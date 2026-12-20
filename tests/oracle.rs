//! E01 contract tests: exhaustive codecs, validation, exact oracle.

use computing_oracle::codec::{
    pack_pentary, pack_ternary, unpack_pentary, unpack_ternary, PENTARY_MAX_CODE, TERNARY_MAX_CODE,
};
use computing_oracle::{
    gemm_pentary, gemm_ternary, Activations, Error, Pentary, PentaryWeights, Ternary,
    TernaryWeights,
};

fn ternary(values: &[i8]) -> Vec<Ternary> {
    values
        .iter()
        .map(|v| Ternary::try_from(*v).unwrap())
        .collect()
}

fn pentary(values: &[i8]) -> Vec<Pentary> {
    values
        .iter()
        .map(|v| Pentary::try_from(*v).unwrap())
        .collect()
}

#[test]
fn ternary_codec_exhaustive_round_trip() {
    for code in 0..=TERNARY_MAX_CODE {
        let weights = unpack_ternary(code).unwrap();
        assert_eq!(pack_ternary(weights), code, "code {code}");
    }
}

#[test]
fn pentary_codec_exhaustive_round_trip() {
    for code in 0..=PENTARY_MAX_CODE {
        let weights = unpack_pentary(code).unwrap();
        assert_eq!(pack_pentary(weights), code, "code {code}");
    }
}

#[test]
fn codec_digit_order_is_least_significant_first() {
    // First weight is the least significant digit.
    assert_eq!(
        pack_ternary(ternary(&[1, -1, -1, -1, -1]).try_into().unwrap()),
        2
    );
    assert_eq!(
        pack_ternary(ternary(&[-1, -1, -1, -1, 1]).try_into().unwrap()),
        2 * 81
    );
    assert_eq!(pack_pentary(pentary(&[2, -2, -2]).try_into().unwrap()), 4);
    assert_eq!(
        pack_pentary(pentary(&[-2, -2, 2]).try_into().unwrap()),
        4 * 25
    );
    // All-zero weights: digits are all 1 (ternary) / 2 (pentary).
    assert_eq!(pack_ternary([Ternary::ZERO; 5]), 121);
    assert_eq!(pack_pentary([Pentary::ZERO; 3]), 62);
}

#[test]
fn codec_rejects_invalid_codes() {
    for code in (TERNARY_MAX_CODE + 1)..=u8::MAX {
        assert_eq!(
            unpack_ternary(code),
            Err(Error::InvalidCode {
                codec: "ternary-base3",
                code,
                max_valid: TERNARY_MAX_CODE,
            })
        );
    }
    for code in (PENTARY_MAX_CODE + 1)..=u8::MAX {
        assert_eq!(
            unpack_pentary(code),
            Err(Error::InvalidCode {
                codec: "pentary-base5",
                code,
                max_valid: PENTARY_MAX_CODE,
            })
        );
    }
}

#[test]
fn weight_validation() {
    for v in [-1, 0, 1] {
        assert_eq!(Ternary::try_from(v).unwrap().value(), i64::from(v));
    }
    for v in [i8::MIN, -2, 2, 127] {
        assert!(matches!(
            Ternary::try_from(v),
            Err(Error::InvalidWeight { value, .. }) if value == v
        ));
    }
    for v in [-2, -1, 0, 1, 2] {
        assert_eq!(Pentary::try_from(v).unwrap().value(), i64::from(v));
    }
    for v in [i8::MIN, -3, 3, 127] {
        assert!(matches!(
            Pentary::try_from(v),
            Err(Error::InvalidWeight { value, .. }) if value == v
        ));
    }
}

#[test]
fn shape_validation() {
    assert!(matches!(
        Activations::new(&[1, 2, 3], 2, 2),
        Err(Error::LengthMismatch {
            expected: 4,
            actual: 3,
            ..
        })
    ));
    assert!(matches!(
        TernaryWeights::new(&ternary(&[1, 0]), 1, 3),
        Err(Error::LengthMismatch { .. })
    ));
    assert!(matches!(
        PentaryWeights::new(&pentary(&[1, 0]), 3, 1),
        Err(Error::LengthMismatch { .. })
    ));
    assert!(matches!(
        Activations::new(&[], usize::MAX, 2),
        Err(Error::ShapeOverflow { .. })
    ));
}

#[test]
fn gemv_ternary_exact() {
    let x = Activations::new(&[10, -20, 30, 127], 1, 4).unwrap();
    let w_data = ternary(&[1, -1, 0, 1, -1, -1, 1, 0]);
    let w = TernaryWeights::new(&w_data, 2, 4).unwrap();
    // row0: 10 + 20 + 0 + 127 = 157; row1: -10 + 20 + 30 + 0 = 40
    assert_eq!(gemm_ternary(&x, &w).unwrap(), vec![157, 40]);
}

#[test]
fn gemv_pentary_extreme_activations() {
    let x = Activations::new(&[i8::MIN, i8::MAX, -1, 1], 1, 4).unwrap();
    let w_data = pentary(&[-2, 2, 2, -2]);
    let w = PentaryWeights::new(&w_data, 1, 4).unwrap();
    // (-128)(-2) + 127*2 + (-1)(2) + 1*(-2) = 256 + 254 - 2 - 2 = 506
    assert_eq!(gemm_pentary(&x, &w).unwrap(), vec![506]);
}

#[test]
fn inner_dimension_mismatch_is_error() {
    let x = Activations::new(&[1, 2, 3], 1, 3).unwrap();
    let w_data = ternary(&[1, 0, -1, 1]);
    let w = TernaryWeights::new(&w_data, 1, 4).unwrap();
    assert_eq!(
        gemm_ternary(&x, &w),
        Err(Error::InnerDimensionMismatch {
            activations_k: 3,
            weights_k: 4,
        })
    );
}

#[test]
fn empty_shape_semantics() {
    // Zero B: empty output.
    let x = Activations::new(&[], 0, 3).unwrap();
    let w_data = ternary(&[1, 0, -1, 1, 1, 1]);
    let w = TernaryWeights::new(&w_data, 2, 3).unwrap();
    assert_eq!(gemm_ternary(&x, &w).unwrap(), Vec::<i64>::new());
    // Zero M: empty output.
    let x = Activations::new(&[5, 6, 7], 1, 3).unwrap();
    let w = PentaryWeights::new(&[], 0, 3).unwrap();
    assert_eq!(gemm_pentary(&x, &w).unwrap(), Vec::<i64>::new());
    // Zero K: exact zeros, B * M of them.
    let x = Activations::new(&[], 2, 0).unwrap();
    let w = TernaryWeights::new(&[], 3, 0).unwrap();
    assert_eq!(gemm_ternary(&x, &w).unwrap(), vec![0, 0, 0, 0, 0, 0]);
}

/// Deterministic xorshift64* so the fixture needs no external crates.
struct Rng(u64);

impl Rng {
    fn next(&mut self) -> u64 {
        let mut s = self.0;
        s ^= s >> 12;
        s ^= s << 25;
        s ^= s >> 27;
        self.0 = s;
        s.wrapping_mul(0x2545_F491_4F6C_DD1D)
    }

    fn i8(&mut self) -> i8 {
        i8::try_from((self.next() % 256) as i16 - 128).unwrap()
    }

    fn pick(&mut self, values: &[i8]) -> i8 {
        values[usize::try_from(self.next() % u64::try_from(values.len()).unwrap()).unwrap()]
    }
}

#[test]
fn gemm_matches_independent_naive_oracle() {
    let (b, k, m) = (7usize, 33usize, 5usize);
    let mut rng = Rng(0x853c_49e6_748f_ea9b);
    let x_data: Vec<i8> = (0..b * k).map(|_| rng.i8()).collect();
    let ternary_data: Vec<i8> = (0..m * k).map(|_| rng.pick(&Ternary::VALUES)).collect();
    let pentary_data: Vec<i8> = (0..m * k).map(|_| rng.pick(&Pentary::VALUES)).collect();

    let naive = |w: &[i8]| -> Vec<i64> {
        let mut y = vec![0i64; b * m];
        for (bi, y_row) in y.chunks_exact_mut(m).enumerate() {
            for (mi, out) in y_row.iter_mut().enumerate() {
                let mut acc = 0i64;
                for ki in 0..k {
                    acc += i64::from(x_data[bi * k + ki]) * i64::from(w[mi * k + ki]);
                }
                *out = acc;
            }
        }
        y
    };

    let x = Activations::new(&x_data, b, k).unwrap();
    let ternary_values = ternary(&ternary_data);
    let ternary_w = TernaryWeights::new(&ternary_values, m, k).unwrap();
    assert_eq!(gemm_ternary(&x, &ternary_w).unwrap(), naive(&ternary_data));
    let pentary_values = pentary(&pentary_data);
    let pentary_w = PentaryWeights::new(&pentary_values, m, k).unwrap();
    assert_eq!(gemm_pentary(&x, &pentary_w).unwrap(), naive(&pentary_data));
}

#[test]
fn codec_then_kernel_agrees_with_unpacked() {
    // Pack a K=10 ternary row as two bytes, unpack, and check the oracle
    // sees the same weights.
    let row = ternary(&[1, 0, -1, 1, 1, -1, -1, 0, 1, 0]);
    let bytes = [
        pack_ternary(row[0..5].try_into().unwrap()),
        pack_ternary(row[5..10].try_into().unwrap()),
    ];
    let mut restored = Vec::new();
    for byte in bytes {
        restored.extend(unpack_ternary(byte).unwrap());
    }
    assert_eq!(restored, row);
    let x_data: Vec<i8> = (-5..5).collect();
    let x = Activations::new(&x_data, 1, 10).unwrap();
    let w = TernaryWeights::new(&restored, 1, 10).unwrap();
    let expected: i64 = x_data
        .iter()
        .zip(row.iter())
        .map(|(xi, wi)| i64::from(*xi) * wi.value())
        .sum();
    assert_eq!(gemm_ternary(&x, &w).unwrap(), vec![expected]);
}
