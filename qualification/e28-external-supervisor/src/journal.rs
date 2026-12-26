//! Strict offline evidence decoder for a bounded text-only journal export.
//! Binary fields, ambiguous or incomplete records, missing anchor and reboot
//! are refused. The eventual native collector must independently attest the
//! boot ID and use an inclusive cursor, without filtering or silent truncation.
use crate::{BootWitness, JournalWindow, ProbeError, ThermalSample};
use std::collections::HashSet;

const MAX_BYTES: usize = 262_144;
const MAX_RECORDS: usize = 1000;

#[derive(Debug, Clone, PartialEq, Eq)]
struct Record {
    boot: String,
    cursor: String,
    monotonic: u64,
    message: String,
}

fn boot_id(value: &str) -> bool {
    value.len() == 32
        && value
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

fn cursor_id(value: &str) -> bool {
    !value.is_empty() && value.len() <= 512 && value.bytes().all(|b| b.is_ascii_graphic())
}

fn record(text: &str) -> Result<Record, ProbeError> {
    let mut boot = None;
    let mut transport = None;
    let mut cursor = None;
    let mut monotonic = None;
    let mut message = None;
    let mut fields = HashSet::new();
    for line in text.lines() {
        let (name, value) = line.split_once('=').ok_or(ProbeError::JournalAccess)?;
        if name.is_empty()
            || !name
                .bytes()
                .all(|b| b.is_ascii_uppercase() || b.is_ascii_digit() || b == b'_')
            || !fields.insert(name)
            || value.chars().any(char::is_control)
        {
            return Err(ProbeError::JournalAccess);
        }
        match name {
            "_BOOT_ID" => boot = Some(value),
            "_TRANSPORT" => transport = Some(value),
            "__CURSOR" => cursor = Some(value),
            "__MONOTONIC_TIMESTAMP" => {
                monotonic = if !value.is_empty() && value.bytes().all(|b| b.is_ascii_digit()) {
                    value.parse::<u64>().ok()
                } else {
                    None
                }
            }
            "MESSAGE" => message = Some(value),
            _ => (),
        }
    }
    let boot = boot
        .filter(|s| boot_id(s))
        .ok_or(ProbeError::JournalAccess)?;
    let cursor = cursor
        .filter(|s| cursor_id(s))
        .ok_or(ProbeError::JournalAccess)?;
    if transport != Some("kernel") {
        return Err(ProbeError::JournalAccess);
    }
    Ok(Record {
        boot: boot.to_owned(),
        cursor: cursor.to_owned(),
        monotonic: monotonic.ok_or(ProbeError::JournalAccess)?,
        message: message.ok_or(ProbeError::JournalAccess)?.to_owned(),
    })
}

fn records(bytes: &[u8]) -> Result<Vec<Record>, ProbeError> {
    if bytes.len() >= MAX_BYTES {
        return Err(ProbeError::JournalAccess);
    }
    let text = std::str::from_utf8(bytes).map_err(|_| ProbeError::JournalAccess)?;
    if text.contains('\r') {
        return Err(ProbeError::JournalAccess);
    }
    let body = text.strip_suffix("\n\n").ok_or(ProbeError::JournalAccess)?;
    let rows = body.split("\n\n");
    let mut result = Vec::new();
    for row in rows {
        if result.len() >= MAX_RECORDS {
            return Err(ProbeError::JournalAccess);
        }
        result.push(record(row)?);
    }
    Ok(result)
}

/// A positive boot witness and inclusive-cursor chain. A continuity failure
/// poisons this session permanently. No silent reset, even on an empty read.
pub struct JournalChain {
    anchor: Record,
    seen: HashSet<String>,
    failed: bool,
}

impl JournalChain {
    /// Establish an independent native boot ID and one exact kernel record.
    /// # Errors
    /// Refuses missing, malformed, multiple, or foreign-boot records.
    pub fn start(native_boot: &str, bytes: &[u8]) -> Result<(Self, BootWitness), ProbeError> {
        let mut rows = records(bytes)?;
        if !boot_id(native_boot) || rows.len() != 1 || rows[0].boot != native_boot {
            return Err(ProbeError::JournalAccess);
        }
        let anchor = rows.pop().ok_or(ProbeError::JournalAccess)?;
        let witness = BootWitness {
            boot_id: anchor.boot.clone(),
            transport: "kernel".to_owned(),
            cursor: anchor.cursor.clone(),
            native_boot_id: native_boot.to_owned(),
        };
        let seen = HashSet::from([anchor.cursor.clone()]);
        Ok((
            Self {
                anchor,
                seen,
                failed: false,
            },
            witness,
        ))
    }

    /// Exact cursor to use inclusively in the next read.
    #[must_use]
    pub fn cursor(&self) -> &str {
        &self.anchor.cursor
    }

    /// Verify the first record exactly repeats the previous anchor, then
    /// accept new unique same-boot records with nondecreasing monotonic time.
    /// An anchor-only read proves no new records in this returned batch.
    /// # Errors
    /// Any missing/changed anchor, repeated cursor, malformed row, reboot,
    /// excessive record count or time regression permanently refuses further reads.
    pub fn advance(
        &mut self,
        native_boot: &str,
        bytes: &[u8],
    ) -> Result<JournalWindow, ProbeError> {
        if self.failed {
            return Err(ProbeError::JournalAccess);
        }
        self.failed = true;
        let rows = records(bytes)?;
        if native_boot != self.anchor.boot || rows.first() != Some(&self.anchor) {
            return Err(ProbeError::JournalAccess);
        }
        let mut last = &self.anchor;
        let mut lines = Vec::new();
        for row in rows.iter().skip(1) {
            if row.boot != native_boot
                || row.monotonic < last.monotonic
                || self.seen.len() >= MAX_RECORDS
                || !self.seen.insert(row.cursor.clone())
            {
                return Err(ProbeError::JournalAccess);
            }
            lines.push(row.message.clone());
            last = row;
        }
        self.anchor = last.clone();
        self.failed = false;
        Ok(JournalWindow { lines })
    }
}

/// Parse exactly one text CSV thermal sample from a trusted query. PCI uses
/// the normalized eight-digit domain; a missing or multiple row is refused.
/// # Errors
/// Refuses malformed identity, invalid compute capability or nonfinite temperature.
pub fn thermal_csv(bytes: &[u8]) -> Result<ThermalSample, ProbeError> {
    let text = std::str::from_utf8(bytes).map_err(|_| ProbeError::Identity)?;
    let mut lines = text.lines();
    let line = lines.next().ok_or(ProbeError::Identity)?;
    if lines.next().is_some() || line.len() > 128 {
        return Err(ProbeError::Identity);
    }
    let mut fields = line.split(',').map(str::trim);
    let pci = fields.next().ok_or(ProbeError::Identity)?;
    let compute_cap = fields.next().ok_or(ProbeError::Identity)?;
    let temp = fields.next().ok_or(ProbeError::Identity)?;
    let (domain, rest) = pci.split_once(':').ok_or(ProbeError::Identity)?;
    let (bus, rest) = rest.split_once(':').ok_or(ProbeError::Identity)?;
    let (device, function) = rest.split_once('.').ok_or(ProbeError::Identity)?;
    let parts = [domain, bus, device, function];
    let Some((major, minor)) = compute_cap.split_once('.') else {
        return Err(ProbeError::Identity);
    };
    let valid_cap = [major, minor]
        .iter()
        .all(|v| !v.is_empty() && v.len() <= 2 && v.bytes().all(|b| b.is_ascii_digit()));
    if fields.next().is_some()
        || !matches!(parts[0].len(), 4 | 8)
        || parts[1].len() != 2
        || parts[2].len() != 2
        || parts[3].len() != 1
        || parts
            .iter()
            .any(|p| !p.bytes().all(|b| b.is_ascii_hexdigit()))
        || !valid_cap
    {
        return Err(ProbeError::Identity);
    }
    let temp_c = temp.parse::<f64>().map_err(|_| ProbeError::Identity)?;
    if !temp_c.is_finite() || temp_c < 0.0 {
        return Err(ProbeError::Identity);
    }
    let pci = if parts[0].len() == 4 {
        format!("0000{pci}")
    } else {
        pci.to_owned()
    };
    Ok(ThermalSample {
        pci: pci.to_ascii_lowercase(),
        compute_cap: compute_cap.to_owned(),
        temp_c,
    })
}
