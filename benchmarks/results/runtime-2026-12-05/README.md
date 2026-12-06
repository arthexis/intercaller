# Runtime investigation — Cortex-A72, 2026-12-05

Stock C-INTERCAL 0.30 (Debian 30:0.30-6+b2), GCC 12.2, CPython 3.11.2,
shared example-node arm64 node. Compiler SHA-256 is recorded in each report.
Upstream source: [intercal_0.30.orig.tar.gz](https://deb.debian.org/debian/pool/main/i/intercal/intercal_0.30.orig.tar.gz),
SHA-256 b38b62a61a3cb5b0d3ce9f2d09c97bd74796979d532615073025a7fff6be1715.
No upstream source is modified or installed.

## Measurement

Three repetitions at 20k, 100k, 500k iterations; nested counters preserve
16-bit wrap. Python alias baseline now wraps on every update as well.
Every output matches an independent modular oracle. Startup measured
separately. Endpoint slope is (median at 500k - median at 20k) / 480k,
not instruction latency. CPU slopes are preferable to wall slopes on this
shared host; separate runs experienced varying load.

| Workload | C, ms | CPython, ms | INTERCAL -Of, ms | CPU slope, C / Python / INTERCAL ns/iteration |
|---|---:|---:|---:|---|
| Arithmetic | 5.46 | 255.30 | 1041.01 | 5.23 / 237.14 / 1988.56 |
| Array stash | 50.66 | 857.08 | 1142.72 | 95.69 / 1468.39 / 2254.91 |
| Alias | 4.80 | 258.49 | 3787.68 | 5.52 / 323.24 / 7353.23 |
| Direct increment | — | — | 985.34 | — / — / 1930.88 |
| Scalar stash | — | — | 1027.65 | — / — / 2039.39 |
| Loop control only | — | — | 732.34 | — / — / 1292.21 |

Elapsed at 500k, excluding diagnostic builds. Startup in arithmetic run:
C 2.97 ms, Python 115.54 ms, INTERCAL 2.21 ms. Earlier short-run arithmetic
win is not a sustained arithmetic win.

## Generated C and allocation probe

Separate -pg generated-C builds linked against stock static runtime give
coarse gprof flat samples, not complete call graphs or libc profiles.
GNU ld wrap counts calls from executable and static objects, not allocator
internals.

| 500k workload | malloc calls |
|---|---:|
| Loop control only | 4,500,225 |
| Arithmetic | 6,500,225 |
| Direct increment | 6,500,225 |
| Scalar stash | 7,000,225 |
| Array stash | 8,500,227 |
| Alias | 6,500,227 |

Arithmetic requests 260 MB cumulative allocation, not live memory.
Array stash requests 552 MB cumulative. Syslib 1009/1010 emit
NEXT/RESUME, STASH/RETRIEVE and bitwise arithmetic even with -Of.
Ordinary arithmetic emits XOR/AND, but alias programs retain indirect
getters/setters and many more SELECT calls. Alias gprof attributes 49.15%
of sampled self time to ick_iselect and 6.44% to ick_mingle; arithmetic
19.67% to ick_retrieve and 9.84% to ick_stash. See raw profiles and counts.

## Experimental SELECT improvement

A link-time wrapper replaces external binary 32-bit SELECT calls with a
loop over set bits of the mask; other bases and widths delegate to stock.
Independent bit-scanning oracle: 65,536 low-byte pairs plus one million
seeded random values with random and four edge masks, 5,065,536 checks.
Both compiled alias variants verify output. Median wall: 5.201 s stock
versus 3.485 s candidate (1.49x). Median CPU: 3.754 s versus 2.706 s
(1.39x; 28% less CPU). This is isolated, not a compiler patch or a
complete conformance test, and not evidence for every mask distribution.

## Upstream roadmap

1. Binary SELECT: narrowly scoped patch after mask-density, all-base,
   architecture and upstream regression tests. Consider sparse/dense
   adaptive implementation and portable fallback.
2. Scalar stashbox allocation: cesspool.c uses one global linked list,
   malloc per node and linear fetch by type/index. Prototype bounded
   scalar freelist preserving saved overload metadata, IGNORE/RETRIEVE,
   per-variable LIFO and backtracking/multithreading in unravel.c.
3. Array snapshots: four allocations per explicit STASH (node,
   descriptor, shape, payload). Audit resize, I/O, external calls and
   backtracking before ownership-safe reuse or copy-on-write.
4. Arithmetic: opt-in native syslib or compiler proof of safe lowering.
   Distribution includes syslibc.c and PIC-specific lowering. Preserve
   NEXT targets, ABSTAIN/REINSTATE, COME FROM, IGNORE, overloads,
   overflow indicators and visible temporary registers; never substitute
   by label alone.
5. Alias optimization: refine conservative whole-program overload
   analysis. Prove variables cannot be overloaded before bypassing
   callbacks. Test rebinding, reverse assignment, STASH/RETRIEVE,
   IGNORE, backtracking, multithreading and error/side-effect order.

Raw reports in this directory are immutable initial results.
