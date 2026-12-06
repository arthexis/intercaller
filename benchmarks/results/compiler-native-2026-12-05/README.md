# Compiler-level native arithmetic (C-INTERCAL 0.30)

Experimental -N option, disabled by default. Use -b -OfN. The patch
operates on parsed tuples before library inclusion and emits guarded
native arithmetic during NEXT code generation. No template whitelist
or generated-C text rewrite.

## Eligibility audit

The existing -O expression and -f flow optimizers remain; already
optimized NEXT tuples are not replaced. Reject non-base-2, user syslib
definitions, other syslib entries, floatlib, probabilistic or initially
abstained statements, nonordinary statement types, weaving, ONCE/AGAIN,
overloading, CREATE, external calls, multithreading/backtracking,
debug/tracing and nonstandard modes. An unconditional final GIVE UP
prevents fallthrough. The actual opened syslib is compared byte-for-byte
against 0.30 syslib.i. The reference is embedded for review; generating
it at upstream build time would improve maintainability.

Only 1009 and 1010 are lowered; register mapping uses the symbol table.
Modular uint16 results, overflow indicator .4 for 1009, .4 for 1010,
other temporaries and saved values are preserved. Checked addition 1000
stays stock. The original NEXT bodies remain. Fallback for tracing,
ignored registers or fewer than 16 free NEXT slots. This assumes
successful allocation and ordinary program execution, not equivalence
of allocator failures or external observation of process resources.
Not a full conformance proof.

## Reproduce

Use pinned upstream source and stock configured headers and static
libraries as documented in ../../upstream/README.md.
Run build_native_compiler.py with --source, --include, --build-dir
(new directory). Release-generated parser sources and regenerated OIL
optimizer are built using GCC -fcommon for old tentative definitions.
Run compiler_contract.py with --source, --ick pointing to rebuilt
compiler, --include, --lib, --syslib pointing to installed syslib.i,
--part positive/negative/deep/options and --output. Set ICKCSKELDIR
to stock skeleton directory. compiler_bench.py takes the same toolchain
arguments (except --source), --output and optional --smoke.
Patch is GPL-2.0-or-later, for upstream 0.30 review.

## Measurements

500,000 iterations, three samples per implementation, shared Cortex-A72
ARM64 node. Same patched compiler with -N off/on, stock runtime and
identical GCC -O2 link flags. All outputs verified.

| Implementation | Median CPU ms | Median wall ms |
|---|---:|---:|
| C | 5.301 | 5.618 |
| CPython | 243.548 | 255.947 |
| INTERCAL -b -Of | 1002.923 | 1063.712 |
| INTERCAL -b -OfN | 29.649 | 31.549 |

33.8x stock and 8.2x CPython CPU improvement for this workload, not
a general language ranking. Raw JSON includes samples. Randomized
fixture checks 448 values, boundary fixture 264. 72/80-deep NEXT
fixtures verify fallback and ICL123I. Other fixtures verify no lowering
and matching output/errors, including 5040 backtracking output lines.
Full upstream regression and broader architecture testing outstanding.
No production integration, installation or deployment.
