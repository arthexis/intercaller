# Expanded native arithmetic — C-INTERCAL 0.30

Opt-in -b -OfN, base 2, same conservative whole-program eligibility as
the initial compiler patch. A second independently reviewable patch
adds 1020, 1039, 1040, 1509, 1510, 1549, 1550 plus guarded non-overflowing
1000 and 1030 (required by the unmodified sieve kernel). All original
library bodies remain. Checked overflow takes the stock error path;
division by zero returns zero. Wide addition and multiply set :4,
not .4, matching actual stock syslib.i rather than its manual or
syslibc.c. 16-bit operations use unsigned long arithmetic and 32-bit
products use unsigned long long. The existing guards now cover all
eleven scalar registers and leave at least 32 free NEXT stack slots.
1500, 1540, 1050, 1520, 1530 and other unsupported entries remain stock
and disqualify the whole program from lowering.

## Tests and reproducibility

238 individual calls (3,094 checked register values), plus 33 mixed
calls (429 values), compared against stock and independent Python
oracles. Includes random and boundary operands, zero divisors,
wrapping increment, checked arithmetic, all six onespots and five
twospots, explicit STASH/RETRIEVE around each call. Both checked
overflow fixtures reproduce ICL000I at (1999) with stock exit status.
Negative admission fixtures also pass. Existing deep-stack and
backtracking contracts remain in CI. Fresh isolated build applied
both compiler patches with zero fuzz and reproduced the measured
compiler SHA-256 763b730a115b12cd73aa27f60fea470c0c457de4151450ddd76abfa872a1ce92.

## Eratosthenes

Identical previous sieve source, exclusive limit 65536, independent
trial-division oracle for all 6542 primes, three repetitions per
implementation. Same rebuilt compiler with -N off/on, stock runtime,
GCC -O2. Shared Cortex-A72 ARM64 host, load averages 5.06/4.06/3.46.
Six static native call sites. Includes output and startup.

| Implementation | CPU ms | Wall ms |
|---|---:|---:|
| C | 4.477 | 4.959 |
| CPython | 170.369 | 188.773 |
| INTERCAL -b -Of | 214.706 | 230.156 |
| INTERCAL -b -OfN | 36.037 | 37.191 |

5.96x stock and 4.73x CPython CPU speedup, 8.05x slower than C.
This is a new sieve, not the 1991 historical trial-division example.
No hard performance gates. Raw JSON retained.

Run build_native_compiler.py, expanded_contract.py (optionally
--label or --mixed), and compiler_bench.py --case sieve with the same
toolchain parameters as the prior compiler experiment. CI adds these
checks and smoke sieve. Full upstream regression, portability and
allocation-failure equivalence still need review. No deployment.
