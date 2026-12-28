#!/usr/bin/env bash
# Rebuild exact pair producer and cross-language wire fixture from pristine archive.
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
loader=$(cd -- "${1:?loader Git checkout required}" && pwd -P)
data=$(cd -- "${2:?independent E28 fixtures required}" && pwd -P)
out=$(cd -- "${3:?empty results directory required}" && pwd -P)
test -z "$(ls -A "$out")"
base=3086137c232594fdd7e164d9f9d15441d38cfa78
driver="$here/../fixtures/e29-driver-timing.patch"
pair="$here/../fixtures/e29-paired-producer.patch"
printf '%s  %s\n' 7fcdfb814804f2631e4f52e98b9f623c23a1dbb751627ea0e2e4a5f724318bde "$driver" 7fba6de6601fafcb53b4b044cd80b3bef7f828916822d1fe8d26d4d6e9d5d29c "$pair" | sha256sum -c -
test "$(git -C "$loader" rev-parse "$base^{commit}")" = "$base"
rustc --version > "$out/rustc.txt"
grep -q '^rustc 1.101.0 ' "$out/rustc.txt"
mkdir "$out/tree" "$out/logs"
git -C "$loader" archive "$base" | tar -x -C "$out/tree"
export CARGO_HOME="$out/cargo" CARGO_TARGET_DIR="$out/target" CARGO_NET_OFFLINE=true CUDA_VISIBLE_DEVICES=""
unset COMPUTING_PTX_GPU RUSTFLAGS CARGO_ENCODED_RUSTFLAGS RUSTDOCFLAGS
cd "$out/tree"
git apply --check "$driver"; git apply "$driver"
git apply --check "$pair"; git apply "$pair"
cd optional/computing-ptx-sm75
grep -x 'pub const LIVE_QUALIFICATION_ENABLED: bool = false;' src/lib.rs
grep -x 'pub const PRODUCTION_READY: bool = false;' src/lib.rs
run(){ local name=$1; shift; "$@" > "$out/logs/$name.log" 2>&1; }
run default-test cargo test --locked --offline
run timing-test cargo test --locked --offline --features e28-owner-stage2,e29-timing
run default-clippy cargo clippy --locked --offline --all-targets -- -D warnings
run timing-clippy cargo clippy --locked --offline --all-targets --features e28-owner-stage2,e29-timing -- -D warnings
run fmt cargo fmt --check
run release-build cargo build --locked --offline --release --features e28-owner-stage2,e29-timing
mkdir -p examples
cp "$here/e29-wire-fixture.rs" examples/e29_wire_fixture.rs
run wire-clippy cargo clippy --locked --offline --features e29-timing --example e29_wire_fixture -- -D warnings
run wire-build cargo build --locked --offline --release --features e29-timing --example e29_wire_fixture
run wire-negative python3 -I -B "$here/test-e29-pair-wire.py" "$data"
run wire-cross python3 -I -B "$here/qualify-e29-wire-offline.py" "$data" "$out/target/release/examples/e29_wire_fixture"
cat "$out/logs/wire-cross.log"
(
  cd "$out"
  sha256sum rustc.txt logs/*.log tree/optional/computing-ptx-sm75/{src/lib.rs,src/pair.rs,src/pair_wire.rs,examples/e29_wire_fixture.rs} target/release/examples/e29_wire_fixture target/release/e28-worker
) | tee "$out/SHA256SUMS"
echo E29_PAIR_PRODUCER_OFFLINE_PASS_NO_GPU
