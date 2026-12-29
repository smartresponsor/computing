#!/usr/bin/env bash
set -euo pipefail
HERE=$(cd -- "$(dirname -- "$0")" && pwd -P)
SUP=$(cd "$HERE/../../../e28-external-supervisor" && pwd -P)
BASE=3086137c232594fdd7e164d9f9d15441d38cfa78
LOADER=/home/alex/smartresponse/.worktrees/computing-e28-loader-v2-20261225
TOOLS=/opt/aeqh-native/toolchains/rust-1.101.0-x86_64-unknown-linux-gnu/bin
ROOT=/home/alex/smartresponse/computing-f3-offline.gA0tCS
D=$(mktemp -d /home/alex/smartresponse/computing-f3-worker.XXXXXX)
echo "RESULTS=$D"
printf '%s  %s\n' 7fcdfb814804f2631e4f52e98b9f623c23a1dbb751627ea0e2e4a5f724318bde "$SUP/fixtures/e29-driver-timing.patch" 7fba6de6601fafcb53b4b044cd80b3bef7f828916822d1fe8d26d4d6e9d5d29c "$SUP/fixtures/e29-paired-producer.patch" | sha256sum -c -
test "$(git -C "$LOADER" rev-parse "$BASE^{commit}")" = "$BASE"
mkdir "$D/tree" "$D/logs"
git -C "$LOADER" archive "$BASE" | tar -x -C "$D/tree"
cd "$D/tree"
git apply --check "$SUP/fixtures/e29-driver-timing.patch"
git apply "$SUP/fixtures/e29-driver-timing.patch"
git apply --check "$SUP/fixtures/e29-paired-producer.patch"
git apply "$SUP/fixtures/e29-paired-producer.patch"
cd optional/computing-ptx-sm75
mkdir -p src/driver
cp "$HERE/f3_contract.rs" src/f3_contract.rs
cp "$HERE/f3_driver.rs" src/driver/f3.rs
cp "$HERE/f3_worker.rs" src/bin/f3-worker.rs
PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -B "$HERE/generate_worker.py" "$ROOT/fixtures" "$ROOT/f3-sm75-0.cubin" "$PWD/src" "$D/worker-manifest.json" | tee "$D/logs/registry.log"
python3 - <<'PY'
from pathlib import Path
p=Path("Cargo.toml");s=p.read_text()
assert s.count('e29-timing = []')==1
s=s.replace('e29-timing = []','e29-timing = []\nf3-held = ["e28-owner-stage2", "e29-timing"]\nf3-native-pair = ["f3-held"]')
s+='\n[[bin]]\nname = "f3-worker"\npath = "src/bin/f3-worker.rs"\nrequired-features = ["f3-held"]\n';p.write_text(s)
p=Path("src/lib.rs");s=p.read_text();s+='\n#[cfg(feature = "f3-held")]\nmod f3_contract;\n#[cfg(feature = "f3-held")]\npub use f3_contract::{Fixture, PreparedF3};\n#[cfg(feature = "f3-held")]\npub use driver::f3::{F3Loader, F3_LIVE_ENABLED, measure_f3_pair};\n';p.write_text(s)
p=Path("src/driver.rs");s=p.read_text();a='    fn open_inner(require_gold: bool, owner_stage1: bool) -> Result<Self, Error> {'
assert s.count(a)==1
s=s.replace(a,a+'\n        Self::open_inner_with_module(require_gold,owner_stage1,load_packed_module)\n    }\n\n    fn open_inner_with_module(require_gold: bool, owner_stage1: bool, load_module: impl FnOnce(&Api)->Result<(*mut c_void,*mut c_void,*mut c_void),Error>) -> Result<Self, Error> {')
a='let (_module, ternary, pentary) = load_packed_module(&guard.api)?;'
assert s.count(a)==1;s=s.replace(a,'let (_module, ternary, pentary) = load_module(&guard.api)?;')
s=s.replace('    fn state() -> ContextState {','    pub(super) fn state() -> ContextState {')
s+='\n#[cfg(feature = "f3-held")]\npub(crate) mod f3;\n'
p.write_text(s)
PY
export PATH="$TOOLS:/usr/bin:/bin" CARGO_HOME="$D/cargo" CARGO_TARGET_DIR="$D/target" CARGO_NET_OFFLINE=true CUDA_VISIBLE_DEVICES=-1
unset COMPUTING_PTX_GPU RUSTFLAGS CARGO_ENCODED_RUSTFLAGS RUSTDOCFLAGS
rustc --version | tee "$D/logs/rustc.log"
grep -x 'pub const LIVE_QUALIFICATION_ENABLED: bool = false;' src/lib.rs
grep -x 'pub const PRODUCTION_READY: bool = false;' src/lib.rs
cargo fmt --all
run(){ local name=$1; shift; set +e; "$@" > "$D/logs/$name.log" 2>&1; s=$?; set -e; printf '%s\t%s\n' "$name" "$s" | tee -a "$D/status.tsv"; if [ "$s" -ne 0 ]; then tail -80 "$D/logs/$name.log"; fi; }
run default-test cargo test --offline --locked
run default-clippy cargo clippy --offline --locked --all-targets -- -D warnings
run f3-test cargo test --offline --locked --features f3-held
run f3-clippy cargo clippy --offline --locked --all-targets --features f3-held -- -D warnings
run fmt cargo fmt --all --check
run f3-build cargo build --release --offline --locked --features f3-held --bin f3-worker
if test -x "$D/target/release/f3-worker"; then
  set +e
  strace -f -e trace=open,openat,openat2,ioctl -o "$D/held.strace" "$D/target/release/f3-worker" --f3-native-pair-candidate </dev/null >"$D/logs/held-stdout.log" 2>"$D/logs/held-stderr.log"; rc=$?
  set -e
  if test "$rc" -eq 78 && test ! -s "$D/logs/held-stdout.log" && grep -qx F3_LIVE_HOLD "$D/logs/held-stderr.log" && ! grep -Eq '(/dev/nvidia|/dev/dri|libcuda\.so|libcudart\.so)' "$D/held.strace"; then printf 'held\t0\n'|tee -a "$D/status.tsv"; else printf 'held\t1\n'|tee -a "$D/status.tsv"; fi
  cp "$D/target/release/f3-worker" "$D/f3-worker-held"
  sha256sum "$D/f3-worker-held"
fi
run native-test cargo test --offline --locked --features f3-native-pair
run native-clippy cargo clippy --offline --locked --all-targets --features f3-native-pair -- -D warnings
run native-build cargo build --release --offline --locked --features f3-native-pair --bin f3-worker
if test -x "$D/target/release/f3-worker"; then
  set +e
  strace -f -e trace=open,openat,openat2,ioctl -o "$D/native-refusal.strace" "$D/target/release/f3-worker" --f3-native-pair-candidate </dev/null >"$D/logs/native-refusal-out.log" 2>"$D/logs/native-refusal-err.log"; rc=$?
  set -e
  if test "$rc" -eq 78 && test ! -s "$D/logs/native-refusal-out.log" && grep -qx F3_LIVE_HOLD "$D/logs/native-refusal-err.log" && ! grep -Eq '(/dev/nvidia|/dev/dri|libcuda\.so|libcudart\.so)' "$D/native-refusal.strace"; then printf 'native-refusal\t0\n'|tee -a "$D/status.tsv"; else printf 'native-refusal\t1\n'|tee -a "$D/status.tsv"; fi
  sha256sum "$D/target/release/f3-worker"; wc -c "$D/target/release/f3-worker"
fi
printf 'RESULTS=%s\n' "$D"
if grep -qv $'\t0$' "$D/status.tsv"; then echo F3_WORKER_FAILURES_RETAINED; exit 1; fi
echo F3_WORKER_OFFLINE_PASS_NO_GPU
