# Intercaller benchmarks

Linux, stock C-INTERCAL 0.30, GCC and CPython. On Debian/Ubuntu install
`intercal gcc python3 python3-jsonschema`, then from the repository root:

```sh
/usr/bin/python3 benchmarks/run.py --smoke --output /tmp/smoke.json
/usr/bin/python3 benchmarks/run.py --output /tmp/full.json
```

The smoke profile checks outputs only; it has a five-minute CI job bound,
per-process timeouts, no performance thresholds and a JSON artifact. Full
defaults to three sequential repetitions; use --repeats and --case to
isolate workloads. --ick and --cc select toolchain executables. Compilation
is excluded from elapsed runtime and recorded separately. C uses -O2;
stock ick uses -b (disable random compiler rejection), default codegen,
and +wimpmode for decimal output. The extension uses -b -e and the existing
generated, policy-checked demo identity binding, not a compiler fork.
No real external provider, credentials or network calls.

| Kernel | Operation | Full size |
|---|---|---:|
| startup | Launch then exit | 1 |
| arithmetic | add 3, uint16 wrap | 20000 |
| arrays | indexed uint16 write/read and modular checksum | 20000 |
| stash | copy/restore 256 uint16 cells, checksum restored value | 5000 |
| alias | write through a reference (slat, pointer, mutable container) | 20000 |
| dispatch | identity calls, checksum and final status/detail | 20 |
| sieve | mark composites from p*p, emit all primes below exclusive bound | 65536 |

Each run compares exact stdout against an independent oracle (trial division
for the sieve, closed-form checksums otherwise). The full sieve checks all
6542 primes. The historical 17-hour program in the compiler distribution
(`examples/primes.doc`, Louis Howell, 1991-12-30) actually used trial
division, not a sieve; this is a new genuine Eratosthenes kernel at the same
limit, not a reproduction of that timing. INTERCAL sources are generated
deterministically with actual runtime loops, not precomputed prime lists.

The mock extension launches a Python subprocess per dispatch through the
existing bridge; the stock NEXT, C and Python identity calls are local
baselines, not policy-equivalent implementations. Other workloads use the
same stock INTERCAL operations, so there is no separate extension column.
C volatile accumulators and noinline copies/calls discourage dead-code
elimination; Python uses packed unsigned-short arrays and a mutable list for
aliasing. C snapshot copies back; Python replaces the array reference.
These are comparable logical workloads, not identical instruction counts.
The sieve includes printing primes and allocation in runtime.

Wall time includes process startup and output, measured with a monotonic
clock in a small native launcher. Linux wait4 reports per-process/descendant maximum RSS (not summed
concurrent memory) and CPU time. The native launcher avoids the Python parent RSS floor; very small executables can still report zero or a noisy RSS.
Samples are rotated by implementation, no warmup is discarded, medians are
descriptive only. Shared-node load, scheduling and toolchain versions affect
results. Do not infer per-operation nanoseconds from short process runs.
Report JSON contains raw samples, output digests, compiler hash, platform
and revision. Use a quiet dedicated node for serious performance claims.

Initial measurements: [Cortex-A72 report](results/README.md).

## Optimization comparison

Pass `--optimizations` to add stock `-O`, `-f`, and `-Of` builds of
the same source. These are C-INTERCAL expression/control-flow optimizers,
not GCC flags. All outputs must match the same oracle. The flag matrix is
covered by bounded CI smoke tests. This does not imply compatibility for
every INTERCAL program (e.g. reverse assignment with `-v` or extensions
using `-e` have flag restrictions). Extension builds keep `-b -e`.
The dispatch case additionally runs a persistent native session binding;
timings include launcher startup and policy validation, and use the same
mock descriptor and output as the legacy bridge.
