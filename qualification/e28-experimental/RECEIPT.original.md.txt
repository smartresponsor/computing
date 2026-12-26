# E28 experimental qualification receipt

Publication baseline: `cdd7fb5a8223c2ede949ac7325eb6554998e8b5d` (origin/master, merge of PR #30, 2026-12-25 22:25:27 -0600).

CPU oracle identity: `src/`, `tests/`, and `Cargo.toml` match `28b1fd9e7b74579038af2fa2d5025217b63feaae`. The diff of those paths is empty, so earlier numerical comparisons still apply to this master. This publication did not launch the GPU again.

This directory is isolated from `src/`. It adds no production dependency and does not change CPU behavior.

The packed backend is not production-ready. This receipt makes no performance claim.

## Byte-identical reviewed artifacts

| File | SHA-256 |
|---|---|
| `gemm_i64_unpacked.ptx` | `2d73a9544829b63bd9c69164309ac372d2aae621338605e8c0be6b56eacf2a46` |
| `gemm_i64_packed.ptx` | `1676e8064ef2e1db6d7fed6e73171b4470d51bc85b013dd8e15a199e3e44e168` |
| `qualify.py` | `a1ea121dca211b44410abf235fa4cf416f8034a819cf90af8a989fc33a91abc2` |
| `ptx_unpacked.py` | `fb98e7cddb0a0e454e520a40d6108bd522a31243a827fbfca45b39f09bcdd598` |
| `ptx_packed.py` | `0bf680b5ec2b47da530ca4754a53d10ddd402d796ed161c570527f7bf980c670` |

## Sanitized manifests

`gpu-ptx.json` and `gpu-packed.json` drop only the `driver_calls` array. Their hashes therefore differ from the raw evidence, which stays in the existing scratch workspace.

| Manifest | Raw SHA-256 | Sanitized SHA-256 | `driver_calls` removed |
|---|---|---|---|
| `gpu-ptx.json` | `bef80cc7125858ffb6831f4933218fd99e749285feaaf42a67212c1a0b3b47c1` | `c90b5706690a679716244d36e6aecdc4837479d5971f8d5664869ea10ea2afff` | 157 |
| `gpu-packed.json` | `42b8854c60bd60282f507275f18b82320d999e58458cc84bd96c4eb428719243` | `9580c2c2d1cdce8a186b1c1e5fbbe9d8e43bebbd1c655754e9db4350f97bc1f7` | 441 |

## Results carried forward

Unpacked kernel `gemm_i64_unpacked` (Vikunja #539 comment #2629, receipt comment #2651): 16 cases, result pass, 14 launches, 39 allocations, peak 10501 bytes, live device bytes 0, temperature about 43.78 C to 45.06 C, mismatches empty. `packed_production_kernel` is false. `speedup_claim` is false.

Packed kernel `gemm_i64_packed` (comment #2652, receipt comment #2661): 25 cases, result pass, 0 mismatches, 46 launches, 111 allocations and 111 frees, peak 20746 bytes, live device bytes 0, temperature about 44.44 C to 44.75 C. `production_ready` is false. `speedup_claim` is false. `silent_unpacked_fallback` is false. The journal line `-- No entries --` is an empty journal. `gpu_window_s` 4.314956 is harness clock time, including telemetry collection, and is not kernel time.

## Rust loader compatibility

The comment #2663 scratch patch `computing-oracle-ptx-packed-loader.patch` has SHA-256 `1ffb0823961ef9795114914a9b7cb73a1072c363db70703f3f1b9cddc32d1fcf`. On a disposable archive of this exact baseline, `patch --dry-run -p1` and `patch -p1` both applied:

- `optional/computing-ptx-sm75/Cargo.toml`
- `optional/computing-ptx-sm75/src/driver.rs`
- `optional/computing-ptx-sm75/src/gemm_i64_packed.ptx`
- `optional/computing-ptx-sm75/src/lib.rs`
- `src/backend.rs`
- `src/contract.rs`
- `src/lib.rs`
- `tests/backend_contract.rs`

`codec.rs`, `kernel.rs`, and `tensor.rs` stayed unchanged. That tree was removed. The loader is not in this publication.

On 2026-12-25 the host had no `rustc`, no `cargo`, no `~/.cargo`, and no `~/.rustup`. Nothing was installed. This session did not compile the loader and did not run a Rust GPU test. A later compile needs rustup stable, rustc, cargo, edition 2021, Rust 1.66 language level, rustfmt, and clippy. The opt-in GPU test is `COMPUTING_PTX_GPU=1` with ignored test `gpu_matches_the_cpu_oracle`.

## Gates

E28 authorization stays `HOLD_OWNER_GO`. Status vocabulary has no completed value, so the backlog status is `in_progress`. E29 and E30 remain `not_started` with authorization `HOLD_OWNER_GO`.

## Checks for this publication

The three Python harnesses are the reviewed bytes, so they still contain their original absolute scratch paths. A rerun writes evidence in that scratch workspace and does not modify `src/`.

- The five copied artifacts match the reviewed SHA-256 values above.
- `sha256sum -c SHA256SUMS.txt` from this directory.
- Both sanitized manifests parse, and `driver_calls` is absent.
- The oracle source diff against `28b1fd9e7b74579038af2fa2d5025217b63feaae` is empty.
- The GPU was not launched again.
- The Rust toolchain was not installed.

`SHA256SUMS.txt` lists the other files in this directory and does not list itself.
