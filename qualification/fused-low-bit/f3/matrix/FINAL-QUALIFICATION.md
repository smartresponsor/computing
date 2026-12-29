# F3 final protected qualification: PASS

Full registered campaign: 48/48 paired sessions, 96 real GPU launches, 2,027,520 exact output bytes against the independent CPU oracle, 1,883 protected sensor samples and 144 role cleanup observations. All four warm launch+sync performance cells satisfy the preregistered blocks8 vs group22 criterion. See [matrix result](GPU-MATRIX-RESULT.md) and [matrix receipt](gpu-matrix-receipt.json).

The owner ran the independent read-only root audit; exported root-owned regular single-link file mode 0444, SHA256 ffb83443c7269d5a8ed13b5f97d3f658d1b486da7581e62ac32154c4416d1668. Reconciled all 48 campaign/index/client-receipt/sensor digests, sample counts, row maxima, 3,945 captured journal queries and 0 new kernel records with exact matrix receipt. Root audit verified protected ledger, raw actual outputs, numeric/wire/timing receipts, supervisor logs, sensor bytes, journal cursor continuity and before/after snapshot captures. Counts and maxima revalidated without GPU execution.

- Max observed temperature: 68.31 C (emergency limit 75 C).
- Max observed GPU power: 19.34 W (sampled, not integrated energy).
- Max VRAM used: 69.0 MiB.
- Max observed sensor gap: 181.0 ms (limit 200 ms).
- No new kernel records in the recorded windows; role cleanup complete, zero active roles/connections, unchanged production service PIDs.
- All four numerical performance cells PASS: warm launch+sync median reductions 23.5%, 56.9%, 36.0%, 54.2% compared with group22. Warm API wall medians do not show comparable gains. Do not infer end-to-end model latency, quality, energy, or cost improvement.
- F3 closed at registered scope; 3/7 research stages complete (F1/F2 negative CPU result, F3 positive GPU kernel result). F4 bounded full-operator experiment next, not authorized for live execution by F3. F5–F7 server work remains separate.

The exported audit is metadata/hash-only (no raw journal messages, binary, or weights); original native evidence remains in root-owned protected custody on Gold. No additional GPU calls. Signed research branch only, production readiness unchanged.
