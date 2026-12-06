# Scalar STASH cache — initial Cortex-A72 measurements

Same 500,000-iteration kernels as the preceding runtime investigation;
stock and patched cesspool.c recompiled with identical GCC -O2 flags and
linked with stock runtime objects. Three samples per variant in separate
paired workload runs. No source program changes. All checksums verified.
Compare CPU medians within each run; load on the shared ARM64 node varies.

| Workload | Stock CPU (s) | Pool CPU (s) | Stock malloc | Pool malloc |
|---|---:|---:|---:|---:|
| Loop control | 0.620598 | 0.421207 | 4500225 | 7 |
| Arithmetic | 1.003189 | 0.679670 | 6500225 | 7 |
| Scalar STASH | 1.015042 | 0.702086 | 7000225 | 7 |
| Array STASH | 1.106786 | 0.828731 | 8500227 | 2000009 |

CPU speedups 1.47x, 1.48x, 1.45x and 1.34x, respectively.
Arithmetic cumulative requested bytes: 260009375 vs 655; these are
instrumented allocation totals, not memory footprint. Array payloads,
dimensions and descriptors are untouched. Cache occupancy is bounded to
64 detached scalar nodes; up to that many are retained until reset/exit.
The previous measurements used the packaged cesspool.o; the new stock
control recompiles the same upstream source to avoid comparing different
compiler settings. The new timings include startup, but at 500k iterations
that cost is small. No speed thresholds are used in CI.

The combined five-workload job and the first three-repeat alias run hit
the remote job's 60-second limit; split jobs preserve verified raw results.
See [the patch and contract methodology](../../upstream/README.md).

Alias supplemental single pair: stock 3.636513 s CPU / 6500227 malloc,
pool 3.331143 s CPU / 9 malloc (1.09x CPU). One repetition only, so this
is preliminary rather than a three-sample median. Both outputs verified.
SELECT and indirect call overhead remain dominant.
