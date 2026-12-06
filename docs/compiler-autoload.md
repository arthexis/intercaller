# Synthetic compiler autoload (#19 / #12)

Opt-in compiler frontend using the native C-INTERCAL parser metadata API
from arthexis/c-intercal PR #11. CLI and IDE share the isolated Runner.

    python3 intercaller_compile.py examples/ide/identity.i --compiler /path/to/ick --autoload-synthetic
    python3 intercaller_compile.py examples/ide/identity.i --compiler /path/to/ick --autoload-synthetic --run

Use a compiler supporting \`ick --syntax-metadata program.i\`. The pinned fork
revision is in ci/native-compiler-revision. Ordinary programs continue to use
the existing compiler; older compilers cannot autoload extensions. No fallback
to inspection of generated C. In the IDE choose "Autoload synthetic extensions"
or load the identity example. Compile-on-edit never executes.

## Resolution and isolation

Without an opening parenthesis compile normally. Otherwise run native syntax
metadata inside Bubblewrap, validate the version and exact numeric schema,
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
for its fixed read-only rootless toolchain. Copy the raw bytes into each new
private workspace; never reuse the post-prelink mutated file. No cache of
program executables or outputs. Cancellation, network isolation, resource
limits and explicit Run are unchanged.

## Reproduce

    python3 -m unittest discover -s tests -p test_compiler_autoload.py -v
    python3 tests/ide_native.py --compiler /path/to/ick
    python3 tests/ide_backend_benchmark.py --compiler /path/to/ick --profile synthetic
    python3 tests/ide_browser.py --compiler /path/to/ick --profile synthetic --benchmark

CI builds the pinned compiler into a disposable fixture on ARM64 and x86-64;
it does not install or update any toolchain. Cold means a fresh Runner/IDE
session, not flushed OS caches; warm uses repeated jobs with the binding
cache populated. Native -e semantics apply to programs with extensions.
Static NEXT only; dynamic CREATE and live providers remain out of scope.
