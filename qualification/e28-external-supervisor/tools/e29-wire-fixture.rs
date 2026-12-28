//! Offline synthetic timing fixture emitter for the actual Rust wire encoder.
//! NEVER a live receipt: fixed mock times, exact independent CPU fixture bytes.
use computing_ptx_sm75::{
    encode_pair_frames, PairBinding, PairOuterTiming, PhaseMeasure, TimedPair, TimedStep,
    TimingSnapshot,
};
use std::{env, fs};
fn main() {
    let args: Vec<String> = env::args().collect();
    assert_eq!(args.len(), 9);
    let raw = fs::read(&args[1]).unwrap();
    let values: usize = args[2].parse().unwrap();
    let output: Vec<i64> = raw[..values * 8]
        .as_chunks::<8>()
        .0
        .iter()
        .map(|a| i64::from_le_bytes(*a))
        .collect();
    let weights: u64 = args[3].parse().unwrap();
    let activation: u64 = args[4].parse().unwrap();
    let guarded = u64::try_from(values * 8 + 64).unwrap();
    let digest = "4".repeat(64);
    let nonce = "1".repeat(32);
    let binding = PairBinding {
        case_id: &args[5],
        campaign_nonce: &nonce,
        worker_sha256: &digest,
        manifest_sha256: &digest,
        supervisor_sha256: &digest,
        packed_sha256: &args[6],
        x_sha256: &args[7],
        y_sha256: &args[8],
        pci: "00000000:01:00.0",
    };
    let phase = |calls, bytes| PhaseMeasure {
        ns: 100,
        calls,
        bytes,
    };
    let make = |cold: bool| {
        let transfers = activation + guarded + if cold { weights } else { 0 };
        let calls = if cold { 3 } else { 2 };
        let launches = if cold { 1 } else { 2 };
        TimedStep {
            output: output.clone(),
            api_wall_ns: 1000,
            phases: TimingSnapshot {
                alloc: phase(calls, transfers),
                h2d: phase(calls, transfers),
                launch_sync: phase(1, 0),
                d2h: phase(1, guarded),
                free: phase(2, activation + guarded),
            },
            launches,
            guard_checks: launches,
            weight_uploads: 1,
            retained_bytes: weights,
        }
    };
    let pair = TimedPair {
        steps: [make(true), make(false)],
        release_weights_ns: 100,
        close_ns: 100,
        execution_pair_wall_ns: 2600,
        release_count: 1,
        final_live_bytes: 0,
    };
    let timing = PairOuterTiming {
        host_prepare_ns: 100,
        context_init_ns: 100,
        pair_wall_ns: 3000,
    };
    for frame in encode_pair_frames(&pair, &binding, timing).unwrap() {
        print!("{frame}");
    }
}
