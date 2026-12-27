# E28 historical experimental evidence — DO NOT RUN / HOLD

**ARCHIVAL EVIDENCE ONLY. Never execute or import the historical Python source
files, including by renaming the .py.txt suffix. E28 authorization is the bounded experiment recorded in OD-2026-12-26-E28; these runs are observation, not qualification;
this publication does not authorize a GPU launch.**

These source bytes and receipts came from experimental E28 runs on 2026-12-25.
Independent review of Vikunja #539 comment #2690 identified a P0 defect: both
historical CUDA Python harnesses pass pointers to u32 sizes in the
CU_JIT_INFO_LOG_BUFFER_SIZE_BYTES and CU_JIT_ERROR_LOG_BUFFER_SIZE_BYTES option
slots instead of numeric byte counts. A driver interpreting those pointer bits
as sizes could write beyond an actual log buffer. Numerical agreement and small
successful historical runs cannot establish the absence of memory corruption.
Their entrypoints also hardcode opt-in and refer to mutable absolute scratch
paths, potentially overwriting the original evidence.

## Immutable provenance

The original [receipt](RECEIPT.original.md.txt) (SHA-256
`04159006a1903202bdf2a4d9b0075a4973d15f90307fc1b999a0489ec550a07b`)
and [checksum manifest](SHA256SUMS.original.txt) are preserved byte-for-byte;
the original manifest names refer to the original publication, not current
archival filenames. The three source artifacts have been renamed to inert
evidence files only; their contents did not change:

| Original filename | Archive filename | Original SHA-256 |
|---|---|---|
| qualify.py | [qualify.py.txt](qualify.py.txt) | a1ea121dca211b44410abf235fa4cf416f8034a819cf90af8a989fc33a91abc2 |
| ptx_unpacked.py | [ptx_unpacked.py.txt](ptx_unpacked.py.txt) | fb98e7cddb0a0e454e520a40d6108bd522a31243a827fbfca45b39f09bcdd598 |
| ptx_packed.py | [ptx_packed.py.txt](ptx_packed.py.txt) | 0bf680b5ec2b47da530ca4754a53d10ddd402d796ed161c570527f7bf980c670 |

PTX and sanitized manifest bytes are unchanged. Run only the safe digest check
`sha256sum -c SHA256SUMS.txt` from this directory. The original receipt retains
the original raw and sanitized evidence digests and the original provisional
observations for audit, not current safety acceptance.

## Independent review and next qualification

- CPU oracle baseline remains 28b1fd9e7b74579038af2fa2d5025217b63feaae.
  Independent CPU-only reproduction compared all 16 unpacked and 25 packed
  historical case input/output hashes. Historical numerical receipts remain
  useful observations; they are not a qualified CUDA execution or performance
  claim.
- The historic driver error potential invalidates host-safety qualification
  from those runs. The packed backend is not production-ready.
- The separate [requalification candidate](../e28-requalification-candidate/README.md)
  is for offline mock and CPU review first. It is not an authorized live
  replay, and it does not import or execute the archived Python source.
- No Rust loader was compiled or qualified. E28 remains in_progress /
  bounded E28 experiment only (OD-2026-12-26-E28); E29 and E30 remain not_started / HOLD_OWNER_GO.
- This remediation did not launch the GPU or change production.
