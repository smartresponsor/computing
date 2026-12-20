# E02 Quintrit qualification harness

Standalone artifact for the E02 receipt in
`docs/e02-quintrit-qualification.md`. It is not part of the
`computing-oracle` library crate and adds no dependency to it.

To reproduce: create a scratch crate whose `src/main.rs` is this
directory's `main.rs`, with path dependencies on this repository
(`computing-oracle`) and on a checkout of `velurex-labs/quintrit`
at pin `7069d80c91de34178204a7baf1ee915bff62ef1c`
(`rust/crates/quintrit-core`), then:

```bash
cargo run --release          # exactness vs E01 oracle
cargo run --release -- bench # raw local metrics
```

The AVX-512 and batch paths require AVX512F/BW/VBMI (and VNNI for
batch); on hosts without them those calls panic by upstream design,
which is itself part of the qualification result.
