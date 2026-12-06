# Synthetic compiler autoload (#19 / #12)

Opt-in compiler frontend using the native C-INTERCAL parser metadata API
from arthexis/c-intercal PR #11. CLI and IDE share the native Runner.

    python3 intercaller_compile.py examples/ide/identity.i --compiler /path/to/ick --autoload-synthetic
    python3 intercaller_compile.py examples/ide/identity.i --compiler /path/to/ick --autoload-synthetic --run

Use a compiler supporting \`ick --syntax-metadata-private program.i\`. The pinned fork
revision is in ci/native-compiler-revision. Ordinary programs continue to use
the existing compiler; older compilers cannot autoload extensions. No fallback
to inspection of generated C. In the IDE choose "Autoload synthetic extensions"
or load the identity example. Compile-on-edit never executes.

## Resolution and local execution

Without an opening parenthesis compile normally. Otherwise run native syntax
metadata in the private job directory, validate the version and exact numeric schema,
subtract local definitions, and resolve static unresolved NEXT labels
4000–4999. Include implicit standard-library definitions; unknown targets
and unsupported non-NEXT extension references fail explicitly.

Only the fixed mock identity descriptor is admitted. Its exact descriptor
lock and existing read grant are re-read before every job. The optimized
binding is pure native identity with the same 1–100 bounds, result, status
and detail semantics as the synthetic Python dispatcher; it cannot invoke a
provider. Required registers are .1, .8, .9 and .10. Authority is a per-job
snapshot; no cached permission, credential, or live transport.

A Runner may cache one bounded raw preprocessed synthetic binding in memory
for its fixed pinned local toolchain. Copy the raw bytes into each new
private workspace; never reuse the post-prelink mutated file. For the fixed
rootless toolchain, synthetic builds use GCC -O0 -pipe instead of -O2.
A Runner additionally holds at most one 4 MiB exact-source ELF snapshot in
memory after a successful compile, keyed by source, binding and compiler
layout file identities/timestamps. Every hit re-parses the source and
revalidates the exact descriptor lock and grant. A changed toolchain stamp
invalidates all caches. The fast driver also caches at most two 256 KiB helper objects (dispatcher
and synthetic binding), using SHA-256 of their exact post-prelink input.
The check occurs in the fresh job directory. A mismatched key recompiles the
helper; different command shapes use the ordinary full GCC path. The
edited program is still compiled and linked on each distinct-source job.
No cache is shared with other sessions or persisted.
The executable is copied into a fresh job directory; stdin is fresh and output is
never cached. Plain programs continue to use ordinary compiler settings.
This assumes the trusted local OS/compiler remains stable during a job;
restart the IDE after upgrading system GCC or its dependencies. Cancellation,
resource limits and explicit Run are unchanged.

## Reproduce

    python3 -m unittest discover -s tests -p test_compiler_autoload.py -v
    python3 tests/ide_native.py --compiler /path/to/ick
    python3 tests/ide_backend_benchmark.py --compiler /path/to/ick --profile synthetic
    python3 tests/ide_browser.py --compiler /path/to/ick --profile synthetic --benchmark
    python3 tests/ide_stage_profile.py --compiler /path/to/ick --repeats 4
    python3 tests/ide_http_latency.py --compiler /path/to/ick --repeats 20

CI builds the pinned compiler into a disposable fixture on ARM64 and x86-64;
it does not install or update any toolchain. Cold means a fresh Runner/IDE
session, not flushed OS caches; warm uses distinct source edits with the binding
cache populated. The private-prelink capability prevents use of older compilers that share a global /tmp dispatcher. Native -e semantics apply to programs with extensions.
Trusted local source only; no filesystem or network isolation. Static NEXT only; dynamic CREATE and live providers remain out of scope.

Stage profile separates wall-clock parser, resolver, binding, preprocessing and whole compiler from GCC child CPU (cc1, assembler, collect2). The loopback HTTP benchmark includes a simulated debounce but not browser rendering; Chromium measures the actual browser on x86-64. Same-source Run cache hits are reported separately. No latency gate on variable-load runners.
