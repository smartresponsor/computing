#!/usr/bin/env bash
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
loader=$(cd -- "${1:?loader checkout}" && pwd -P)
data=$(cd -- "${2:?E28 independent reference data}" && pwd -P)
out=$(cd -- "${3:?empty output}" && pwd -P)
test -z "$(ls -A "$out")"
base=3086137c232594fdd7e164d9f9d15441d38cfa78
driver="$here/../fixtures/e29-driver-timing.patch"
pair="$here/../fixtures/e29-paired-producer.patch"
printf '%s  %s\n' 7fcdfb814804f2631e4f52e98b9f623c23a1dbb751627ea0e2e4a5f724318bde "$driver" 7fba6de6601fafcb53b4b044cd80b3bef7f828916822d1fe8d26d4d6e9d5d29c "$pair" | sha256sum -c -
mkdir "$out/tree" "$out/logs"
rustc --version > "$out/rustc.txt";grep -q '^rustc 1.101.0 ' "$out/rustc.txt"
git -C "$loader" archive "$base" | tar -x -C "$out/tree"
(cd "$out/tree";git apply --check "$driver";git apply "$driver";git apply --check "$pair";git apply "$pair")
p="$out/tree/optional/computing-ptx-sm75";mkdir -p "$p/src/bin/e29_worker"
cp "$here/e29-held-worker.rs" "$p/src/bin/e29-worker.rs"
cp "$here/e29-held-worker-core.rs" "$p/src/bin/e29_worker/held.rs"
python3 -I -B "$here/e29-generate-registry.py" "$here/../fixtures/e28-stage3-v1.json" "$data" "$p/src/bin/e29_worker/registry.rs"
export CARGO_HOME="$out/cargo" CARGO_TARGET_DIR="$out/target" CARGO_NET_OFFLINE=true CUDA_VISIBLE_DEVICES=""
unset COMPUTING_PTX_GPU RUSTFLAGS CARGO_ENCODED_RUSTFLAGS RUSTDOCFLAGS
cd "$p";cargo fmt
run(){ local name=$1;shift;"$@" >"$out/logs/$name.log" 2>&1; }
run entry-test cargo test --locked --offline --release --features e28-owner-stage2,e29-timing --bin e29-worker
run feature-clippy cargo clippy --locked --offline --features e28-owner-stage2,e29-timing --bin e29-worker -- -D warnings
run default-clippy cargo clippy --locked --offline --bin e29-worker -- -D warnings
run entry-build cargo build --locked --offline --release --features e28-owner-stage2,e29-timing --bin e29-worker
if "$out/target/release/e29-worker" --e29-native-pair-candidate </dev/null >"$out/logs/refusal.out" 2>"$out/logs/refusal.err";then exit 1;fi
test ! -s "$out/logs/refusal.out";grep -x E29_NATIVE_ROLE_REQUIRED "$out/logs/refusal.err"
(cd "$out";sha256sum rustc.txt logs/* tree/optional/computing-ptx-sm75/src/bin/{e29-worker.rs,e29_worker/held.rs,e29_worker/registry.rs} target/release/e29-worker)|tee "$out/SHA256SUMS"
echo E29_HELD_ENTRY_REPLAY_PASS_NO_GPU
