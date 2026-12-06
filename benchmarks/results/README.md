# Initial measurements — 2026-12-05 (Monterrey)

Measured on a shared four-core Cortex-A72 Linux arm64 node, GCC 12.2,
CPython 3.11.2 and stock Debian C-INTERCAL package 30:0.30-6+b2 (extracted
into a temporary directory). Load averages 3.31/3.15/2.92 at start;
three trials per workload, all exact outputs verified. The JSON records the
benchmark implementation revision and all individual timing/RSS samples.

Median elapsed milliseconds:

| Workload | C | CPython | C-INTERCAL | Intercaller |
|---|---:|---:|---:|---:|
| Startup | 1.669 | 76.289 | 1.854 | — |
| Arithmetic | 5.806 | 136.455 | 181.300 | — |
| Arrays | 2.700 | 109.661 | 241.671 | — |
| STASH/RETRIEVE | 8.847 | 197.225 | 91.317 | — |
| Alias | 1.591 | 72.833 | 160.434 | — |
| Dispatch (20 calls) | 2.077 | 77.511 | 1.903 | 4513.958 |
| Eratosthenes (65536 exclusive) | 4.405 | 181.012 | 735.983 | — |

Median maximum RSS, KiB:

| Workload | C | CPython | C-INTERCAL | Intercaller |
|---|---:|---:|---:|---:|
| Startup | 928 | 8560 | 1016 | — |
| Arithmetic | 1184 | 8684 | 1364 | — |
| Arrays | 1184 | 8940 | 1492 | — |
| STASH/RETRIEVE | 1184 | 8912 | 1368 | — |
| Alias | 1184 | 8676 | 1368 | — |
| Dispatch | 1184 | 8684 | 1364 | 16452 |
| Eratosthenes | 1312 | 9052 | 1492 | — |

All 22 implementation/workload pairs passed all three trials (66 executions).
The full sieve emitted 6542 primes, checked against independent trial division.
Stock INTERCAL was faster than CPython for startup and snapshot/restore,
but slower for arithmetic, array traversal, aliasing and sieve. Short
dispatch loops are dominated by startup. Intercaller's existing extension
bridge starts a Python process per call and validates policy, unlike the
local identity baselines; its 20 calls took ~4.51 s on this loaded host.
This points to a possible persistent-dispatch optimization, not a measured
language-intrinsic cost. RSS values are high-water marks, not total
concurrent memory.

These results are descriptive measurements on a busy node, not performance
targets or a controlled CPU-isolated experiment. See the parent README for
the workloads, limitations and reproduction instructions. No live services
were used.
