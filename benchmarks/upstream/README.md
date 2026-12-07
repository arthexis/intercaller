# C-INTERCAL 0.30 upstream experiment

This directory contains a **benchmark-only** source patch and contract suite.
Neither the installed compiler nor Intercaller's production runtime is changed.
The source patch is intended for review against C-INTERCAL 0.30, not yet
submitted to an upstream maintainer.

## Reproduce

Use stock C-INTERCAL 0.30, GCC, GNU ld, Python 3 and patch on Linux.
Obtain the original source archive from
https://deb.debian.org/debian/pool/main/i/intercal/intercal_0.30.orig.tar.gz
and verify SHA-256
b38b62a61a3cb5b0d3ce9f2d09c97bd74796979d532615073025a7fff6be1715.
Extract it separately; the harness checks the exact cesspool.c hash and
patches a temporary copy only. Provide the installed stock headers and
static libraries (libick.a, libickmt.a):

```sh
python3 benchmarks/upstream/pool_bench.py --source /path/to/intercal-0.30 \
  --include /path/to/ick-headers --lib /path/to/ick-libraries \
  --case arithmetic --case control --output arithmetic.json
python3 benchmarks/upstream/pool_bench.py --source /path/to/intercal-0.30 \
  --include /path/to/ick-headers --lib /path/to/ick-libraries \
  --smoke --repeats 1 --output smoke.json
```

Repeat with --case scalar-stash --case stash or --case alias to keep
individual jobs bounded. Timing uses the same generated C, same compiler
flags, stock-vs-patched cesspool.o built from the same upstream source and
the stock static library for remaining objects. Separate instrumentation
counts executable/static library allocation calls. Both builds must match
the modular oracle. Raw samples include CPU and elapsed time.

## Cache design and semantic coverage

Only detached scalar boxes enter the 64-slot cache. Active stash lists,
the stock per-variable LIFO search and all array snapshot allocation and
copying remain unchanged. Reused nodes receive the same type/index/value
and getter/setter assignments as new nodes. Ignored retrieves pop the node
without restoring the value or metadata. Cache reset frees detached boxes;
at process exit, up to 64 cached nodes are retained until OS reclamation.
The active-list clone/discard logic in unravel.c still uses ordinary
malloc/free; the cooperative scheduler shares only allocator capacity,
not saved values. No ABI/layout change or native-thread safety claim.

Contract suite:
* Three rounds of 300 simultaneous scalar boxes, interleaved types and
  indices, arbitrary retrieval ordering, ignored restore and null metadata
  reuse. Exact wrapped allocation/free counts assert the cache bound and
  reset (stock 903/903; pool 772/772).
* Compiled upstream IGNORE/RETRIEVE and ignored array fixtures.
* Compiled alias rebinding/restore with independent expected values.
* Empty stash after recycling must raise ICL436I with matching exit status.
* Upstream permute.i (-m): stock/pool byte equality plus independent
  oracle for all 720 six-element permutations (5040 output lines).

## SELECT compatibility

The independent reference test in select_probe.c is supplemented with
select_contract.c against the actual linked stock implementation:
2,971,040 comparisons, including exhaustive 8-bit pairs, every binary
mask density 0..32, random full-width words, boundary values, and valid
operands in bases 3..7. Non-binary calls use the original implementation.
The preceding SELECT benchmark also tests compiled alias output. CI
runs the expanded contract on x86-64; measured local evidence is ARM64.
No universal proof, full upstream torture suite, or non-32-bit platform
validation is claimed. Dense-mask performance and additional woven-thread
and reverse-assignment tests remain desirable before upstream submission.

The patch modifies GPL-2.0-or-later C-INTERCAL code; it is offered under
the same terms as upstream cesspool.c. No upstream source is vendored.

## Native arithmetic research

See [results and scope](../results/native-arithmetic-2026-12-05/README.md).
Run native_arithmetic.py with --source, --syslib, --include, --lib,
--output and --case arithmetic or alias. The guarded lowering is
restricted to known templates, not wired into the compiler or runtime.
Use --contract-only boundary, control or backtracking for bounded tests.

## Compiler-level native arithmetic

See [compiler patch and measured results](../results/compiler-native-2026-12-05/README.md).
The isolated compiler-native.patch adds experimental -N. Build with
build_native_compiler.py; test with compiler_contract.py and compiler_bench.py.
No production integration or automatic use.

## Expanded arithmetic and compiler fork

See [expanded arithmetic and sieve results](../results/expanded-compiler-2026-12-05/README.md).
The second compiler-expanded.patch applies after compiler-native.patch.
The build helper applies both, and expanded_contract.py validates full
register effects and mixed operations. See [fork proposal](FORK.md).

## Source licensing scope

The three source patches `scalar-stash-cache.patch`, `compiler-native.patch`
and `compiler-expanded.patch` modify C-INTERCAL 0.30 and retain its
GPL-2.0-or-later terms. See the verbatim upstream [COPYING](COPYING).
Preserve upstream copyright and applicable separate skeleton/manual terms.
The verified upstream source archive and hash are identified above; the
public compiler development repository is https://github.com/arthexis/c-intercal .
This notice does not select a license for independently authored Intercaller code.
