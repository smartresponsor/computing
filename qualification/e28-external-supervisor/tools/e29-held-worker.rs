//! Held E29 entry: distinct native-role-only binary; exact READY/GO; no fallback.
#![forbid(unsafe_code)]
#[cfg(all(feature = "e29-timing", feature = "e28-owner-stage2"))]
#[path = "e29_worker/held.rs"]
mod held;
fn main() {
    const {
        assert!(!computing_ptx_sm75::LIVE_QUALIFICATION_ENABLED);
        assert!(!computing_ptx_sm75::PRODUCTION_READY);
    }
    #[cfg(all(feature = "e29-timing", feature = "e28-owner-stage2"))]
    let result = held::entry();
    #[cfg(not(all(feature = "e29-timing", feature = "e28-owner-stage2")))]
    let result: Result<(), &str> = Err("E29_NATIVE_ENTRY_DISABLED");
    if let Err(reason) = result {
        eprintln!("{reason}");
        std::process::exit(1);
    }
}
