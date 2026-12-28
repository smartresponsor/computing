//! Offline protocol and actual harmless process fixtures; no host telemetry.
#![cfg(target_os = "linux")]
use computing_gpu_supervisor::capture::{capture, CaptureFault};
use computing_gpu_supervisor::journal::{thermal_csv, JournalChain};
use std::process::Command;
use std::time::{Duration, Instant};

const BOOT: &str = "0123456789abcdef0123456789abcdef";
fn row(boot: &str, cursor: &str, time: u64, message: &str) -> String {
    format!("__CURSOR={cursor}\n__MONOTONIC_TIMESTAMP={time}\n_BOOT_ID={boot}\n_TRANSPORT=kernel\nMESSAGE={message}\n\n")
}
fn fixture(code: &str, ms: u64) -> Result<Vec<u8>, CaptureFault> {
    let mut cmd = Command::new("/usr/bin/python3");
    cmd.args(["-I", "-B", "-c", code]);
    capture(
        cmd,
        Instant::now() + Duration::from_millis(ms),
        Duration::from_secs(1),
    )
}
#[test]
fn captures_exact_output_and_rejects_unclean_child() {
    assert_eq!(fixture("print('ok')", 2000).unwrap(), b"ok\n");
    assert_eq!(
        fixture("import sys; print('bad', file=sys.stderr)", 2000),
        Err(CaptureFault::Unclean)
    );
    assert_eq!(
        fixture("raise SystemExit(3)", 2000),
        Err(CaptureFault::Unclean)
    );
}
#[test]
fn capture_bounds_both_streams_and_deadline() {
    assert_eq!(fixture("print('x'*262144)", 2000), Err(CaptureFault::Limit));
    assert_eq!(
        fixture("import sys; print('x'*8192,file=sys.stderr)", 2000),
        Err(CaptureFault::Limit)
    );
    assert_eq!(
        fixture("import time; time.sleep(30)", 150),
        Err(CaptureFault::Deadline)
    );
    assert_eq!(
        fixture("print('not executed')", 0),
        Err(CaptureFault::Deadline)
    );
}
#[test]
fn journal_anchor_and_empty_delta_are_positive_evidence() {
    let a = row(BOOT, "s=one", 10, "initial");
    let b = row(BOOT, "s=two", 10, "new kernel line");
    let c = row(BOOT, "s=three", 20, "last");
    let (mut chain, witness) = JournalChain::start(BOOT, a.as_bytes()).unwrap();
    assert_eq!(witness.cursor, "s=one");
    assert_eq!(
        chain.advance(BOOT, a.as_bytes()).unwrap().lines,
        [] as [String; 0]
    );
    assert_eq!(
        chain
            .advance(BOOT, format!("{a}{b}{c}").as_bytes())
            .unwrap()
            .lines,
        ["new kernel line", "last"]
    );
    assert_eq!(chain.cursor(), "s=three");
    assert_eq!(
        chain.advance(BOOT, c.as_bytes()).unwrap().lines,
        [] as [String; 0]
    );
}
#[test]
fn discontinuity_is_permanent() {
    let a = row(BOOT, "s=one", 10, "initial");
    let foreign = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    let invalid = [
        String::new(),
        row(BOOT, "s=two", 12, "missing anchor"),
        row(BOOT, "s=one", 10, "changed anchor"),
        format!("{a}{}", row(foreign, "s=two", 12, "reboot")),
        format!("{a}{}", row(BOOT, "s=two", 9, "backwards")),
        format!("{a}{a}"),
        format!("{a}__CURSOR\njunk\n\n"),
        format!("{a}{}", row(BOOT, "s=two", 12, "new").trim_end()),
    ];
    for bad in invalid {
        let (mut chain, _) = JournalChain::start(BOOT, a.as_bytes()).unwrap();
        assert!(chain.advance(BOOT, bad.as_bytes()).is_err(), "{bad:?}");
        assert!(chain.advance(BOOT, a.as_bytes()).is_err());
    }
    let (mut chain, _) = JournalChain::start(BOOT, a.as_bytes()).unwrap();
    assert!(chain.advance(foreign, a.as_bytes()).is_err());
}
#[test]
fn malformed_export_and_repeated_old_cursor_are_refused() {
    let a = row(BOOT, "s=one", 10, "initial");
    let b = row(BOOT, "s=two", 11, "new");
    for bad in [
        a.replace("_TRANSPORT=kernel", "_TRANSPORT=stdout"),
        a.replace("MESSAGE=initial", "MESSAGE=initial\nMESSAGE=duplicate"),
        a.replace("MESSAGE=initial", "MESSAGE=bad\r"),
        a.replace("__MONOTONIC_TIMESTAMP=10", "__MONOTONIC_TIMESTAMP=+10"),
        format!("{a}{b}"),
    ] {
        assert!(JournalChain::start(BOOT, bad.as_bytes()).is_err());
    }
    let (mut chain, _) = JournalChain::start(BOOT, a.as_bytes()).unwrap();
    chain.advance(BOOT, format!("{a}{b}").as_bytes()).unwrap();
    assert!(chain
        .advance(
            BOOT,
            format!("{b}{}", row(BOOT, "s=one", 12, "duplicate")).as_bytes()
        )
        .is_err());
}
#[test]
fn thermal_query_requires_single_finite_sample() {
    let s = thermal_csv(b"0000:01:00.0, 7.5, 50\n").unwrap();
    assert_eq!(s.pci, "00000000:01:00.0");
    assert_eq!(s.compute_cap, "7.5");
    assert!((s.temp_c - 50.0).abs() < f64::EPSILON);
    for bad in [
        "0000:01:00.0, 7.5, NaN\n",
        "0000:01:00.0, 7.5, -1\n",
        "0000:01:00.0, 7.5, N/A\n",
        "0000:01:00.0, 7.5, 50\n0000:01:00.0, 7.5, 51\n",
        "not-pci, 7.5, 50\n",
        "0000.01.00.0, 7.5, 50\n",
        "0000:01:00.0, 7.5, 50, extra\n",
    ] {
        assert!(thermal_csv(bad.as_bytes()).is_err());
    }
}
#[test]
fn capture_and_continuity_compose_without_live_host_queries() {
    let bytes = fixture("print('__CURSOR=s=one\\n__MONOTONIC_TIMESTAMP=10\\n_BOOT_ID=0123456789abcdef0123456789abcdef\\n_TRANSPORT=kernel\\nMESSAGE=initial\\n')", 2000).unwrap();
    let (mut chain, _) = JournalChain::start(BOOT, &bytes).unwrap();
    assert_eq!(
        chain.advance(BOOT, &bytes).unwrap().lines,
        [] as [String; 0]
    );
}
#[test]
fn journal_session_cap_cannot_silently_reset() {
    use std::fmt::Write as _;
    let a = row(BOOT, "s=first", 0, "initial");
    let (mut chain, _) = JournalChain::start(BOOT, a.as_bytes()).unwrap();
    let mut batch = a;
    for i in 1..1000 {
        write!(batch, "{}", row(BOOT, &format!("s={i}"), i, "line")).unwrap();
    }
    assert_eq!(
        chain.advance(BOOT, batch.as_bytes()).unwrap().lines.len(),
        999
    );
    let current = row(BOOT, "s=999", 999, "line");
    assert!(chain
        .advance(
            BOOT,
            format!("{current}{}", row(BOOT, "s=1000", 1000, "line")).as_bytes()
        )
        .is_err());
}
