# F3 GPU layout matrix — 48/48 pairs exact (client audit)

48 paired sessions, 96 real launches of pinned CUDA cubin on Gold, 3 repeats per cell/arm, all registered cases in exact order. 2,027,520 actual output bytes match independent frozen CPU byte oracle. 1883 sensor samples, 144 role cleanup observations removed, zero active roles and zero socket connections, unchanged production PIDs. First four protected receipts were a mandatory root renewal prerequisite; new 44 protected raw files are not independently accessible from Bootstrap UID1000. Protected coordinator/supervisor and client verified admission, guards, exact result, journal/thermal policy and cleanup for every pair. No independent peak temperature or power claimed until root audit.

## Warm launch + sync medians (host monotonic µs; smaller better)
|Cell|Group22|Group19|Blocks8|Predecoded|Blocks8 vs Group22|
|---|---:|---:|---:|---:|---:|
|576x1536-b1|56.695|78.977|43.375|47.791|0.765x|
|576x1536-b4|125.136|227.209|53.931|88.529|0.431x|
|1536x576-b1|56.465|87.523|36.147|47.681|0.640x|
|1536x576-b4|160.058|280.693|73.265|80.111|0.458x|

## Warm API wall medians (ms; smaller better)
|Cell|Group22|Group19|Blocks8|Predecoded|
|---|---:|---:|---:|---:|
|576x1536-b1|7.412|7.206|7.732|17.089|
|576x1536-b4|8.017|7.437|7.686|19.438|
|1536x576-b1|7.847|6.929|6.799|17.240|
|1536x576-b4|7.608|7.548|7.424|17.020|

Numerical performance gate (blocks8 within 10% of group22 in any of four cells): **PASS**. Full F3 evidence gate requires independent root raw verification; no F4 runtime authorization from these results. Cold times, phase minima/maxima, three raw repeats and context/host/API times are included in receipt. This is a kernel-layout experiment, not real-model throughput, quality, energy, or proof of CPU/GPU superiority. Small n=3 and fixed cell ordering; UTC owner switch between first pilot and remaining observations is disclosed. Stable source, no additional runs, no production change.
