//! Synthetic timing only; real expected bytes from fixed registry. No device invocation.
use computing_ptx_sm75::{
    encode_pair_frames, PairBinding, PairOuterTiming, PhaseMeasure, TimedPair, TimedStep,
    TimingSnapshot,
};
#[path = "../src/bin/f3-worker/registry.rs"]
mod registry;
const MANIFEST: &str = include_str!("../src/bin/f3-worker/manifest-pin.txt");
fn phase(calls: u64, bytes: u64) -> PhaseMeasure {
    PhaseMeasure {
        ns: 10,
        calls,
        bytes,
    }
}
fn main() {
    let args: Vec<_> = std::env::args().skip(1).collect();
    assert_eq!(args.len(), 3);
    let output = std::path::Path::new(&args[0]);
    for case in registry::CASES {
        let values: Vec<i64> = case
            .y
            .as_chunks::<8>()
            .0
            .iter()
            .copied()
            .map(i64::from_le_bytes)
            .collect();
        let weights = u64::try_from(case.weight.len() + case.scale.len()).unwrap();
        let guarded = u64::try_from(case.y.len() + 64).unwrap();
        let transient = u64::try_from(case.x.len()).unwrap() + guarded;
        let step = |cold: bool| {
            let (calls, bytes, count) = if cold {
                (3, transient + weights, 1)
            } else {
                (2, transient, 2)
            };
            TimedStep {
                output: values.clone(),
                api_wall_ns: 100,
                phases: TimingSnapshot {
                    alloc: phase(calls, bytes),
                    h2d: phase(calls, bytes),
                    launch_sync: phase(1, 0),
                    d2h: phase(1, guarded),
                    free: phase(2, transient),
                },
                launches: count,
                guard_checks: count,
                weight_uploads: 1,
                retained_bytes: weights,
            }
        };
        let pair = TimedPair {
            steps: [step(true), step(false)],
            release_weights_ns: 100,
            close_ns: 100,
            execution_pair_wall_ns: 500,
            release_count: 1,
            final_live_bytes: 0,
        };
        let binding = PairBinding {
            case_id: case.id,
            campaign_nonce: "11111111111111111111111111111111",
            worker_sha256: &args[1],
            manifest_sha256: MANIFEST,
            supervisor_sha256: &args[2],
            packed_sha256: case.packed_sha,
            x_sha256: case.x_sha,
            y_sha256: case.y_sha,
            pci: "00000000:01:00.0",
        };
        let frames = encode_pair_frames(
            &pair,
            &binding,
            PairOuterTiming {
                host_prepare_ns: 100,
                context_init_ns: 100,
                pair_wall_ns: 1000,
            },
        )
        .unwrap();
        std::fs::write(output.join(format!("{}.wire", case.id)), frames.concat()).unwrap();
    }
    println!("F3_RUST_WIRE_SYNTHETIC_TIMING_PASS 16");
}
