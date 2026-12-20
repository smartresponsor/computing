//! Exact packed codecs for low-bit weights.
//!
//! Digit order is part of the contract: the first weight in the group is the
//! least significant digit of the packed byte.
//!
//! - Ternary: five weights per byte, base 3. Digit = value + 1, so
//!   -1 -> 0, 0 -> 1, 1 -> 2. Code = `sum(digit_i * 3^i)` for i in 0..5.
//!   Valid codes are 0..=242 (3^5 = 243 states); 243..=255 are errors.
//! - Pentary: three weights per byte, base 5. Digit = value + 2, so
//!   -2 -> 0, -1 -> 1, 0 -> 2, 1 -> 3, 2 -> 4.
//!   Code = `sum(digit_i * 5^i)` for i in 0..3.
//!   Valid codes are 0..=124 (5^3 = 125 states); 125..=255 are errors.
//!
//! Invalid codes are rejected, never wrapped or saturated.

use crate::contract::{Error, Pentary, Ternary};

/// Ternary weights packed into one byte.
pub const TERNARY_PER_BYTE: usize = 5;
/// Largest valid ternary base-3 code (3^5 - 1).
pub const TERNARY_MAX_CODE: u8 = 242;
/// Pentary weights packed into one byte.
pub const PENTARY_PER_BYTE: usize = 3;
/// Largest valid pentary base-5 code (5^3 - 1).
pub const PENTARY_MAX_CODE: u8 = 124;

/// Pack exactly five ternary weights into one base-3 byte.
///
/// The first weight is the least significant digit.
#[must_use]
pub fn pack_ternary(weights: [Ternary; TERNARY_PER_BYTE]) -> u8 {
    let mut code: u16 = 0;
    let mut place: u16 = 1;
    for w in weights {
        // value in {-1,0,1}, so digit in {0,1,2}; code <= 242 by construction.
        let digit = u16::try_from(w.value() + 1).unwrap_or(0);
        code += digit * place;
        place *= 3;
    }
    u8::try_from(code).unwrap_or(0)
}

/// Unpack one base-3 byte into five ternary weights.
///
/// The first weight is the least significant digit.
///
/// # Errors
///
/// Returns [`Error::InvalidCode`] for codes 243..=255.
pub fn unpack_ternary(code: u8) -> Result<[Ternary; TERNARY_PER_BYTE], Error> {
    if code > TERNARY_MAX_CODE {
        return Err(Error::InvalidCode {
            codec: "ternary-base3",
            code,
            max_valid: TERNARY_MAX_CODE,
        });
    }
    let mut rest = code;
    let mut out = [Ternary::ZERO; TERNARY_PER_BYTE];
    for slot in &mut out {
        let digit = rest % 3;
        rest /= 3;
        // digit in {0,1,2}, so value in {-1,0,1} is always admitted.
        *slot = Ternary::try_from(i8::try_from(digit).unwrap_or(0) - 1).unwrap_or(Ternary::ZERO);
    }
    Ok(out)
}

/// Pack exactly three pentary weights into one base-5 byte.
///
/// The first weight is the least significant digit.
#[must_use]
pub fn pack_pentary(weights: [Pentary; PENTARY_PER_BYTE]) -> u8 {
    let mut code: u16 = 0;
    let mut place: u16 = 1;
    for w in weights {
        // value in {-2..2}, so digit in {0..4}; code <= 124 by construction.
        let digit = u16::try_from(w.value() + 2).unwrap_or(0);
        code += digit * place;
        place *= 5;
    }
    u8::try_from(code).unwrap_or(0)
}

/// Unpack one base-5 byte into three pentary weights.
///
/// The first weight is the least significant digit.
///
/// # Errors
///
/// Returns [`Error::InvalidCode`] for codes 125..=255.
pub fn unpack_pentary(code: u8) -> Result<[Pentary; PENTARY_PER_BYTE], Error> {
    if code > PENTARY_MAX_CODE {
        return Err(Error::InvalidCode {
            codec: "pentary-base5",
            code,
            max_valid: PENTARY_MAX_CODE,
        });
    }
    let mut rest = code;
    let mut out = [Pentary::ZERO; PENTARY_PER_BYTE];
    for slot in &mut out {
        let digit = rest % 5;
        rest /= 5;
        // digit in {0..4}, so value in {-2..2} is always admitted.
        *slot = Pentary::try_from(i8::try_from(digit).unwrap_or(0) - 2).unwrap_or(Pentary::ZERO);
    }
    Ok(out)
}
