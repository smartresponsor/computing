#!/bin/bash
# Offline only: never execute an optional CUDA binary or an ignored test.
set -euo pipefail
umask 077
[[ $# == 1 ]] || { echo 'Usage: qualify-stage2-matrix-offline.sh LOADER_WORKTREE'; exit 2; }
HERE="$(cd -- "$(dirname -- "$0")" && pwd -P)"
(
  cd "$HERE/.."
  sha256sum -c - <<'SHA256'
4965b06894ac58c7a58ab0398360ae6f5855b1d493ee4a9526eb20008f29a804  tools/stage2-matrix.py
037e86c3cbd234f170f691dc331eda3ab8474c7ecf5a24b782143614af7134df  tools/test-stage2-matrix.py
c206639742e9312dc8063e70b2d12d680a35f98723caa17acb3a86104461ab08  fixtures/e28-matrix-v1.json
28875b59a2f40fc3c798bef5ffc9416ee75a3da77c503454147aa5f6019b263c  fixtures/e28-matrix-oracle.rs
SHA256
)
SOURCE="$(realpath -- "$1")"
PIN=2fcf52a61b3977bbc9c9f1f4bae4a2ae1ac1e9ff
[[ "$(id -u)" == 1000 ]] || { echo E28_OWNER_UID_REQUIRED >&2; exit 1; }
[[ "$(git -C "$SOURCE" rev-parse HEAD)" == "$PIN" ]] || { echo E28_LOADER_PIN_MISMATCH >&2; exit 1; }
[[ -z "$(git -C "$SOURCE" status --porcelain)" ]] || { echo E28_LOADER_WORKTREE_DIRTY >&2; exit 1; }
# Use the same owner-pinned Rust environment as the earlier Stage 1 build.
export PATH=/home/alex/.cargo/bin:/usr/bin:/bin
export CARGO_HOME=/home/alex/.cargo RUSTUP_HOME=/home/alex/.rustup
export RUSTUP_TOOLCHAIN=stable-x86_64-unknown-linux-gnu CARGO_NET_OFFLINE=true
export CARGO_TERM_COLOR=never CUDA_VISIBLE_DEVICES=
unset COMPUTING_PTX_GPU RUSTFLAGS CARGO_ENCODED_RUSTFLAGS RUSTDOCFLAGS
command -v cargo >/dev/null || { echo E28_CARGO_UNAVAILABLE >&2; exit 1; }
command -v rustc >/dev/null || { echo E28_RUSTC_UNAVAILABLE >&2; exit 1; }
[[ "$(rustc --version | awk '{print $2}')" == 1.101.0 ]] || { echo E28_RUST_TOOLCHAIN_MISMATCH >&2; exit 1; }
echo E28_OWNER_OFFLINE_TOOLCHAIN_PASS
D=$(mktemp -d "$HOME/smartresponse/e28-matrix-offline.XXXXXX")
echo "E28_MATRIX_RESULTS=$D"
mkdir "$D/tree" "$D/logs"
git -C "$SOURCE" archive --format=tar "$PIN" | tar -xf - -C "$D/tree"
python3 -I -B "$HERE/stage2-matrix.py" --check "$HERE/../fixtures/e28-matrix-v1.json" | tee "$D/logs/manifest.log"
python3 -I -B "$HERE/test-stage2-matrix.py" 2>&1 | tee "$D/logs/python-tests.log"
install -m 0400 "$HERE/../fixtures/e28-matrix-oracle.rs" "$D/tree/tests/e28_matrix_oracle.rs"
python3 -I -B "$HERE/stage2-matrix.py" --emit-oracle-input "$D/tree/tests/e28-matrix-oracle.bin" | tee "$D/logs/input.log"
printf '%s  %s\n' e334a88aa94f7ee3ac89731d23567b5db1df8ea58572458dcf73560dd784a7cf "$D/tree/tests/e28-matrix-oracle.bin" | sha256sum -c -
(
  cd "$D/tree"
  export CARGO_NET_OFFLINE=true CARGO_TARGET_DIR="$D/target"
  rustc --version
  cargo --version
  cargo test --locked --offline --test e28_matrix_oracle
  cargo test --locked --offline
) 2>&1 | tee "$D/logs/rust-cpu.log"
sha256sum "$D/tree/tests/e28-matrix-oracle.bin" "$D/tree/tests/e28_matrix_oracle.rs" "$D/logs/"*.log
echo E28_MATRIX_RUST_CPU_PASS_NO_GPU
