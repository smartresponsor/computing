//! Held F3 exact input contract. No CUDA API, files or admission side effects.
use computing_oracle::backend::sha256;
use std::fmt::Write;
/// Exact offline case, generated from the sealed F3 registry.
#[derive(Clone, Copy)]
pub struct Fixture {
    /// Fixed registry identifier.
    pub id: &'static str,
    /// 0 group22, 1 group19, 2 blocks8, 3 predecoded.
    pub arm: u8,
    /// Matrix rows.
    pub m: usize,
    /// Inner dimension.
    pub k: usize,
    /// Batch.
    pub b: usize,
    /// Packed digit stream.
    pub weight: &'static [u8],
    /// Exact positive i64 scale units little endian.
    pub scale: &'static [u8],
    /// Signed int8 activations as bytes.
    pub x: &'static [u8],
    /// Independent i64 little-endian outputs.
    pub y: &'static [u8],
    /// Weight payload hash.
    pub w_sha: &'static str,
    /// Scale payload hash.
    pub s_sha: &'static str,
    /// Combined aligned weight+scale payload hash.
    pub packed_sha: &'static str,
    /// Activation hash.
    pub x_sha: &'static str,
    /// Output hash.
    pub y_sha: &'static str,
}
/// Validated fixture, not a grant. Construction requires exact CPU parity.
pub struct PreparedF3 {
    pub(crate) fixture: Fixture,
    pub(crate) combined: Vec<u8>,
    pub(crate) expected: Vec<i64>,
}
fn hex(b: &[u8]) -> String {
    b.iter()
        .fold(String::with_capacity(b.len() * 2), |mut s, v| {
            write!(s, "{v:02x}").expect("write String");
            s
        })
}
fn take_radix(mut v: u64, out: &mut [u8]) -> Result<(), &'static str> {
    for d in out {
        *d = u8::try_from(v % 5).map_err(|_| "DIGIT")?;
        v /= 5;
    }
    if v == 0 {
        Ok(())
    } else {
        Err("NONCANONICAL")
    }
}
fn le(b: &[u8]) -> u64 {
    b.iter().rev().fold(0, |v, d| (v << 8) | u64::from(*d))
}
fn decode(arm: u8, p: &[u8], out: &mut [u8; 64]) -> Result<(), &'static str> {
    match arm {
        0 => {
            for (i, v) in p[..21].iter().enumerate() {
                take_radix(u64::from(*v), &mut out[3 * i..3 * i + 3])?;
            }
            if !(60..=64).contains(&p[21]) {
                return Err("TAIL");
            }
            out[63] = p[21] - 60;
        }
        1 => {
            take_radix(le(&p[..8]), &mut out[..27])?;
            take_radix(le(&p[8..16]), &mut out[27..54])?;
            take_radix(le(&p[16..19]), &mut out[54..])?;
        }
        2 => {
            for j in 0..8 {
                let bit = 19 * j;
                let off = bit / 8;
                let sh = bit % 8;
                let end = (off + 4).min(19);
                let v = (le(&p[off..end]) >> sh) & 524_287;
                take_radix(v, &mut out[8 * j..8 * j + 8])?;
            }
        }
        3 => {
            if p.iter().any(|d| *d >= 5) {
                return Err("DIGIT");
            }
            out.copy_from_slice(p);
        }
        _ => return Err("ARM"),
    }
    Ok(())
}
impl PreparedF3 {
    /// Construct only from fixed bounded shapes and exact payload hashes.
    /// # Errors
    /// Shape, length, digest, canonical digits, scale bounds or oracle mismatch.
    pub fn new(f: Fixture) -> Result<Self, &'static str> {
        if !matches!((f.m, f.k), (576, 1536) | (1536, 576)) || !matches!(f.b, 1 | 4) {
            return Err("F3_SHAPE");
        }
        let stride = match f.arm {
            0 => 22,
            1 | 2 => 19,
            3 => 64,
            _ => return Err("F3_ARM"),
        };
        let n = f.m * f.k / 64;
        if f.weight.len() != n * stride
            || f.scale.len() != n * 8
            || f.x.len() != f.b * f.k
            || f.y.len() != f.b * f.m * 8
            || !f.weight.len().is_multiple_of(8)
        {
            return Err("F3_LENGTH");
        }
        if f.weight.len() + f.scale.len() + f.x.len() + f.y.len() + 64 > 64 * 1024 * 1024 {
            return Err("F3_BUDGET");
        }
        for (raw, pin) in [
            (f.weight, f.w_sha),
            (f.scale, f.s_sha),
            (f.x, f.x_sha),
            (f.y, f.y_sha),
        ] {
            if hex(&sha256(raw)) != pin {
                return Err("F3_INPUT_DIGEST");
            }
        }
        let mut combined = Vec::with_capacity(f.weight.len() + f.scale.len());
        combined.extend_from_slice(f.weight);
        combined.extend_from_slice(f.scale);
        if hex(&sha256(&combined)) != f.packed_sha {
            return Err("F3_COMBINED_DIGEST");
        }
        let units: Vec<i64> = f
            .scale
            .as_chunks::<8>()
            .0
            .iter()
            .copied()
            .map(i64::from_le_bytes)
            .collect();
        let bound = i64::MAX / (256 * i64::try_from(f.k).map_err(|_| "K")?);
        if units.iter().any(|s| *s <= 0 || *s > bound) {
            return Err("F3_SCALE");
        }
        let expected: Vec<i64> =
            f.y.as_chunks::<8>()
                .0
                .iter()
                .copied()
                .map(i64::from_le_bytes)
                .collect();
        let kg = f.k / 64;
        let mut actual = vec![0_i64; f.b * f.m];
        for m in 0..f.m {
            for g in 0..kg {
                let idx = m * kg + g;
                let mut d = [0; 64];
                decode(f.arm, &f.weight[idx * stride..(idx + 1) * stride], &mut d)?;
                for b in 0..f.b {
                    let mut dot = 0_i64;
                    for (k, v) in d.iter().enumerate() {
                        dot += (i64::from(*v) - 2)
                            * i64::from(i8::from_le_bytes([f.x[b * f.k + g * 64 + k]]));
                    }
                    actual[b * f.m + m] = actual[b * f.m + m]
                        .checked_add(dot.checked_mul(units[idx]).ok_or("F3_MUL")?)
                        .ok_or("F3_SUM")?;
                }
            }
        }
        if actual != expected {
            return Err("F3_ORACLE");
        }
        Ok(Self {
            fixture: f,
            combined,
            expected,
        })
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn canonical_edges() {
        let mut d = [0; 64];
        let mut a = [0; 22];
        a[21] = 60;
        assert!(decode(0, &a, &mut d).is_ok());
        a[0] = 125;
        assert!(decode(0, &a, &mut d).is_err());
        let mut b = [0; 19];
        b[..8].copy_from_slice(&7_450_580_596_923_828_125_u64.to_le_bytes());
        assert!(decode(1, &b, &mut d).is_err());
        let mut c = [0; 19];
        c[..3].copy_from_slice(&390_625_u32.to_le_bytes()[..3]);
        assert!(decode(2, &c, &mut d).is_err());
        d[0] = 5;
        let mut out = [0; 64];
        assert!(decode(3, &d, &mut out).is_err());
    }
}
