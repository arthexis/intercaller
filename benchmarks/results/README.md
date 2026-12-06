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

## Native persistent dispatch and stock optimization — 2026-12-05

Same shared Cortex-A72 host and toolchain, three repetitions per workload.
These are contemporaneous comparisons; the intermediate bridge revision
and the final lazy-initialization revision are separate runs under different
host load. All output checks passed.

| 20 mock calls | Original subprocess bridge | Persistent session |
|---|---:|---:|
| Initial native bridge | 5180.531 ms | 664.783 ms |
| With lazy MCP initialization | 4430.951 ms | 223.726 ms |

Final persistent dispatch is 19.8x faster (94.95% less elapsed time) than
the legacy bridge measured in the same run. This includes one Python
launcher startup and live policy checks; it is not a measurement of
steady-state individual RPC latency. The final peak RSS was 16784 KiB
versus 16452 KiB for the subprocess bridge (not summed concurrent memory).
It does not claim that the extension bridge is faster than direct Python
function calls. Provider-specific subprocesses, network and other costs
are outside this synthetic mock test.

| Full workload | CPython | Stock -b | -b -O | -b -f | -b -Of |
|---|---:|---:|---:|---:|---:|
| Arithmetic, ms | 111.042 | 178.138 | 70.342 | 150.800 | 45.547 |
| Sieve, ms | 141.546 | 692.557 | 403.730 | 586.655 | 229.728 |

Combined optimizations yield 3.91x speedup over default INTERCAL for
arithmetic (2.44x faster than CPython), and 3.01x for the sieve (still
1.62x slower than CPython). All 6542 prime outputs were verified.
Full-sized optimization measurements cover arithmetic and sieve; CI
covers the entire seven-workload matrix at smoke sizes, including aliases.
No upstream compiler modifications, service changes or real provider calls.

Raw reports:
- [Initial dispatch](2026-12-05-dispatch-initial.json)
- [Final dispatch](2026-12-05-dispatch-persistent.json)
- [Optimizer matrix](2026-12-05-optimizer-matrix.json)
