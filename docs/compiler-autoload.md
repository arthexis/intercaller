# Synthetic compiler autoload (#19 / #12)

Opt-in compiler frontend for C-INTERCAL 0.29/0.30. CLI and IDE use the
same isolated Runner; binaries and intermediate files are ephemeral.

    python3 intercaller_compile.py examples/ide/identity.i --autoload-synthetic
    python3 intercaller_compile.py examples/ide/identity.i --autoload-synthetic --run

Without the option, ordinary C-INTERCAL is used. In the IDE choose
"Autoload synthetic extensions" or load the identity example.
Compile-on-edit never runs a program. Responses report selected labels
and resolution time.

## Resolution and authority

Without an opening parenthesis compile normally. Otherwise invoke native
ick with fixed -b -e -c arguments inside Bubblewrap. Inspect bounded
generated C for emitted NEXT references, local definitions, and the
external register table, stripping C comments and literals. Never link
or execute probe output. Subtract locally defined labels before selecting
unresolved NEXT targets in 4000–4999. Unknown labels fail explicitly;
with a selected extension, unresolved ordinary NEXT/reverse targets fail
closed. Compile original source normally if no binding is selected.

Only the checked-in mock identity descriptor is admitted, requiring
its exact descriptor lock and existing read grant. Copy the existing
grant; source text never grants authority. Generate only selected binding
C, then compile with -e. Explicit Run uses the same isolated workspace.

The native ABI requires referenced registers .1 (input), .8 (result),
.9 (status), and .10 (detail). Missing registers produce a diagnostic.
No aliases, live providers, package downloads, user-supplied manifests,
credentials, installation, deployment or browser-controlled compiler flags.

## Limitations

This is a compiler-driver integration, not a new native parser flag.
It depends on the compiler's emitted external-mode C format; unknown
formats fail closed. As -c embeds raw source in C comments, the probe
rejects comment terminators and backslash/trigraph splices. Static NEXT
targets only, not dynamic CREATE or reverse extension dispatch.
Native -e semantics apply when bindings are linked. A future native
parsed-label metadata interface can remove the probe format dependency.
This remains a trusted-local-user sandbox, not a multi-tenant service.

## Reproduce

    python3 -m unittest discover -s tests -p test_compiler_autoload.py -v
    python3 tests/ide_native.py --compiler /path/to/ick
    python3 tests/ide_backend_benchmark.py --compiler /path/to/ick --profile synthetic
    python3 tests/ide_browser.py --compiler /path/to/ick --profile synthetic --benchmark

CI tests native behavior and latency on x86-64 and ARM64 and Chromium
on x86-64. Cold means fresh Runner/IDE session, not flushed OS caches;
warm uses repeated jobs, without compilation caching.
