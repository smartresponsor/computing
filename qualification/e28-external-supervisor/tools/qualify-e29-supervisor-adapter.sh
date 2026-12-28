#!/usr/bin/env bash
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
base=$(cd -- "${1:?exact generated Stage3 supervisor source}" && pwd -P)
data=$(cd -- "${2:?E28 reference data}" && pwd -P)
out=$(cd -- "${3:?empty output}" && pwd -P)
test -z "$(ls -A "$out")"
(cd "$base";printf '%s  %s\n' 6dafe12be14abd6f91329fc739471706aca0de5f47388bd1e3be59a042b62f19 Cargo.toml 1e30a08e0df49c49f6ebc5b5d12be557664d2168b4c561a891e26c37bd3a2285 src/native_collector.rs 31a11ea07d9bae952a0a7d5f540b1e4168b6f5715b79017597334e7d00ce2369 src/worker_ipc.rs 257a18444c112a082750481e9dc8bf8244ce8f689ae179fd955058688eec2324 tests/worker_ipc.rs | sha256sum -c -)
patch="$here/../fixtures/e29-supervisor-adapter.patch"
printf '%s  %s\n' 98d3493a985e4d7f033b105cab8244d07aa47bd9757d6cff810c6702853076f5 "$patch" | sha256sum -c -
mkdir "$out/tree" "$out/logs"
cp -a "$base/." "$out/tree/"
rustc --version > "$out/rustc.txt";grep -q '^rustc 1.101.0 ' "$out/rustc.txt"
export CARGO_HOME="$out/cargo" CARGO_TARGET_DIR="$out/target" CARGO_NET_OFFLINE=true CUDA_VISIBLE_DEVICES="" E28_STAGE3_REFERENCE_DIR="$data"
unset COMPUTING_PTX_GPU RUSTFLAGS CARGO_ENCODED_RUSTFLAGS RUSTDOCFLAGS
cd "$out/tree";git apply --check "$patch";git apply "$patch"
run(){ local name=$1;shift;"$@" >"$out/logs/$name.log" 2>&1; }
run default-test cargo test --locked --offline
run feature-test cargo test --locked --offline --features e29-native-pair
run default-clippy cargo clippy --locked --offline --all-targets -- -D warnings
run feature-clippy cargo clippy --locked --offline --all-targets --features e29-native-pair -- -D warnings
run fmt cargo fmt --check
run native-hold cargo test --locked --offline --release --features e29-native-pair --lib native_collector::tests::owner_native_e29_capsule -- --ignored --exact --nocapture
grep -x E29_COORDINATOR_ROLE_REQUIRED_NO_GPU "$out/logs/native-hold.log"
echo E29_SUPERVISOR_REPLAY_PASS_NO_GPU
