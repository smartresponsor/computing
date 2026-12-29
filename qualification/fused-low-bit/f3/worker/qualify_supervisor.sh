#!/usr/bin/env bash
set -euo pipefail
HERE=$(cd -- "$(dirname -- "$0")" && pwd -P)
D=$(mktemp -d /home/alex/smartresponse/computing-f3-supervisor.XXXXXX); echo "RESULTS=$D"
B=/home/alex/smartresponse/m5-real-gpu.xsZi55/supervisor
(cd "$B"; find Cargo.toml Cargo.lock src tests -type f -print0 | sort -z | xargs -0 sha256sum) > "$D/base-SHA256SUMS"
cp -a "$B" "$D/tree"
cd "$D/tree"
sha256sum -c "$D/base-SHA256SUMS" >/dev/null
/usr/bin/python3 -I -B "$HERE/generate_supervisor.py" "$PWD" /home/alex/smartresponse/computing-f3-offline.gA0tCS/fixtures
export PATH=/opt/aeqh-native/toolchains/rust-1.101.0-x86_64-unknown-linux-gnu/bin:/usr/bin:/bin CARGO_HOME="$D/cargo" CARGO_TARGET_DIR="$D/target" CARGO_NET_OFFLINE=true CUDA_VISIBLE_DEVICES=-1 E28_STAGE3_REFERENCE_DIR=/home/alex/smartresponse/e28-stage3-offline.LuZUrO/data F3_REFERENCE_DIR=/home/alex/smartresponse/computing-f3-offline.gA0tCS/fixtures
unset COMPUTING_PTX_GPU RUSTFLAGS CARGO_ENCODED_RUSTFLAGS RUSTDOCFLAGS
cargo fmt --all
mkdir "$D/logs"
run(){ local name=$1; shift; set +e; "$@" > "$D/logs/$name.log" 2>&1; s=$?; set -e; printf '%s\t%s\n' "$name" "$s" | tee -a "$D/status.tsv"; if [ "$s" -ne 0 ]; then tail -80 "$D/logs/$name.log"; fi; }
run default-test cargo test --locked --offline
run default-clippy cargo clippy --locked --offline --all-targets -- -D warnings
run feature-test cargo test --locked --offline --features f3-native-pair
run feature-clippy cargo clippy --locked --offline --all-targets --features f3-native-pair -- -D warnings
run fmt cargo fmt --check
run refusal cargo test --locked --offline owner_native_f3_capsule -- --ignored --nocapture
run native-refusal cargo test --locked --offline --features f3-native-pair owner_native_f3_capsule -- --ignored --nocapture
run release-build cargo test --locked --offline --release --features f3-native-pair --lib --no-run
grep -F F3_NATIVE_ENTRY_HELD_NO_GPU "$D/logs/refusal.log"
grep -F F3_COORDINATOR_ROLE_REQUIRED_NO_GPU "$D/logs/native-refusal.log"
BIN=$(sed -n 's/^  Executable unittests src\/lib.rs (\(.*\))$/\1/p' "$D/logs/release-build.log" | tail -1)
test -x "$BIN"; cp "$BIN" "$D/f3-supervisor"; sha256sum "$D/f3-supervisor"; wc -c "$D/f3-supervisor"
echo "RESULTS=$D"; cat "$D/status.tsv"; if grep -qv $'\t0$' "$D/status.tsv"; then echo F3_SUPERVISOR_FAILURES_RETAINED; exit 1; fi
echo F3_SUPERVISOR_OFFLINE_PASS_NO_GPU
