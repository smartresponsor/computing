#!/usr/bin/env bash
# Pure offline qualification of the opt-in instrumentation patch.
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
loader=$(cd -- "${1:?loader Git checkout required}" && pwd -P)
out=$(cd -- "${2:?empty results directory required}" && pwd -P)
test -z "$(ls -A "$out")"
base=3086137c232594fdd7e164d9f9d15441d38cfa78
patch="$here/../fixtures/e29-driver-timing.patch"
printf '%s  %s\n' 7fcdfb814804f2631e4f52e98b9f623c23a1dbb751627ea0e2e4a5f724318bde "$patch" | sha256sum -c -
test "$(git -C "$loader" rev-parse "$base^{commit}")" = "$base"
rustc --version > "$out/rustc.txt"
grep -q '^rustc 1.101.0 ' "$out/rustc.txt"
mkdir "$out/tree" "$out/logs"
git -C "$loader" archive "$base" | tar -x -C "$out/tree"
export CARGO_HOME="$out/cargo" CARGO_TARGET_DIR="$out/target" CARGO_NET_OFFLINE=true CUDA_VISIBLE_DEVICES=""
unset COMPUTING_PTX_GPU RUSTFLAGS CARGO_ENCODED_RUSTFLAGS RUSTDOCFLAGS
cd "$out/tree"
git apply --check "$patch"
git apply "$patch"
cd optional/computing-ptx-sm75
grep -x 'pub const LIVE_QUALIFICATION_ENABLED: bool = false;' src/lib.rs
grep -x 'pub const PRODUCTION_READY: bool = false;' src/lib.rs
run(){ local name=$1; shift; "$@" > "$out/logs/$name.log" 2>&1; }
run default-test cargo test --locked --offline
run timing-test cargo test --locked --offline --features e28-owner-stage2,e29-timing
run default-clippy cargo clippy --locked --offline --all-targets -- -D warnings
run timing-clippy cargo clippy --locked --offline --all-targets --features e28-owner-stage2,e29-timing -- -D warnings
run fmt cargo fmt --check
run build cargo build --locked --offline --release --features e28-owner-stage2,e29-timing
(
  cd "$out"
  sha256sum rustc.txt logs/*.log tree/optional/computing-ptx-sm75/{Cargo.toml,src/driver.rs,src/lib.rs,src/timing.rs} target/release/e28-worker
) | tee "$out/SHA256SUMS"
echo E29_DRIVER_TIMING_OFFLINE_PASS_NO_GPU
