# Guarded native arithmetic and combined runtime — Cortex-A72

500,000 iterations of the previous arithmetic and alias kernels.
Stock/patched cesspool objects use identical GCC -O2 flags; generated C
uses stock ick -b -Of. CPU time includes process launch. Arithmetic:
three repetitions; alias: two (bounded remote execution). Every checksum
matches the independent oracle. Shared ARM64 node, varying load.

| Implementation | Arithmetic CPU ms | Alias CPU ms |
|---|---:|---:|
| C | 4.483 | 4.329 |
| CPython | 237.688 | 258.865 |
| Stock INTERCAL | 988.630 | 3641.437 |
| Scalar cache | 677.741 | 3341.588 |
| SELECT | 997.347 | 2665.330 |
| Cache + SELECT | 684.648 | 2349.211 |
| Native lowering | 28.298 | not admitted |
| Native lowering + cache + SELECT | 28.274 | not admitted |
| Upstream syslibc (-eE) | 455.382 | not attempted |

Lowered combined arithmetic is 35.0x faster than stock, 8.4x faster
than CPython, 6.3x slower than C in CPU time. Median elapsed times:
994.794 ms stock, 249.753 ms Python, 33.725 ms lowered combined.
Combined cache + SELECT improves alias CPU 1.55x over stock.
SELECT alone does not materially improve this arithmetic kernel.

## Scope and semantic tests

The transformer admits exact generated templates and a boundary contract,
a pinned syslib.i hash and recognized freshly generated C shape.
It does not lower arbitrary source, checked addition (1000), overloads,
external calls, internal syslib entry points, user-defined arithmetic
labels, COME FROM, abstention or choicepoints. The original syslib and
call paths remain. Runtime fallback covers tracing, deep NEXT stacks,
and ignored arithmetic registers. Not a production optimizer or proof.

Upstream syslibc.c is not generally equivalent: its external-call ABI
bypasses overload callbacks and omits internal labels and some
IGNORE/REMEMBER effects. Observed ignored.i output: stock 0,99,88,0,1;
syslibc 0,99,99,0,99. Checked overflow stock emits ICL000I at (1999)
and exits 0; syslibc emits its own error and exits 1. Neither is silently
substituted.

Boundary: 22 addition/subtraction calls across 11 pairs, 264 checked
values per variant, .4 overflow flags, all six registers, STASH/RETRIEVE
and forced-stock fallback. Nine admission cases rejected. Actual
stock/combined tests preserve IGNORE, checked overflow, COME FROM,
ABSTAIN, nested NEXT/RESUME and 5040 backtracking output lines.
The expanded suite was split after exceeding the remote 60-second cap.

Reproduce with pinned upstream 0.30 source, headers and stock toolchain
as documented in ../../upstream/README.md. Pass --syslib pointing to
installed syslib.i, --case arithmetic or alias and --output. Use
--contract-only boundary/control/backtracking for bounded tests.
No compiler or installed runtime changes and no deployment.
