# F3 four-pair GPU pilot — client audit PASS; full qualification pending

Owner-authorized 2026-12-29 UTC, exact worker/supervisor/profile at 8f1abf48bdaf0065e1096d586e982eefe5ded8ca. Owner root switch (one-time) completed; original M5 protected evidence audit was a mandatory switch prerequisite. Four paired sessions, one CUDA cold and one warm launch each (8 real launches) via Bootstrap, no additional manual commands per case. The four-case grant has been consumed. No production restarts; unchanged service PIDs. Each actual cold/warm output exactly matched its frozen independent CPU oracle byte for byte (576 i64 each, 36,864 total bytes). Client contract revalidated full timing and reconstructed wire hashes, guard counts, exact output and zero outstanding device bytes. 167 sensor samples; all 12 role cleanup observations removed, zero roles active, all three sockets accepted exactly four and have zero connections. Each run admitted two consecutive idle samples <=67 C; internal limits unchanged. No independently exported protected raw sensor/journal/ledger audit of this F3 batch (UID1000 cannot read it), so no new peak temperature, power, or independent protected host claim beyond successful supervisor/client checks. Future protected audit required before renewing scope.

|Layout|Cold API ms|Warm API ms|Cold launch+sync µs|Warm launch+sync µs|
|---|---:|---:|---:|---:|
|group22|14.399|9.719|864.316|137.466|
|group19|8.767|7.175|137.283|73.606|
|blocks8|12.047|7.732|110.440|34.346|
|predecoded|22.034|20.427|78.984|47.791|

The single-cell pilot (576 x 1536, B=1, one repeat per arm, fixed order) supports continuing the preregistered balanced matrix: blocks8 warm launch+sync is 34.346 µs versus group22 137.466 µs, and group19 73.606 µs. This is an exploratory signal only: one measurement per arm, order and CUDA driver/cache effects confounded, and the preregistered ratio of medians is not yet evaluated. No model-level throughput claim; API times include other costs, and predecoded is not automatically faster end-to-end. Remaining 44/48 paired sessions conditional on a new bounded authorization. Keep F4 held until full F3 performance/correctness/safety gate; R730 F5 distinct.

Client receipts and exact payloads remain on Gold outside Git. Metadata-only receipt and checksum here; no raw weights/output or binaries committed. Pinned raw paths and hashes in receipt, including protected role hashes returned by coordinator.
