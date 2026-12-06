# Local browser IDE (first #12 increment)

Linux only. Run as a regular local user from the reviewed checkout:

    python3 local_ide.py
    python3 local_ide.py --compiler ~/.local/intercaller-toolchain/current/bin/ick

Install C-INTERCAL and util-linux using your ordinary administrator-managed
package or pinned toolchain workflow. The server chooses an ephemeral port
on 127.0.0.1 only and prints a local URL. Open it on the same computer; stop
the server with Ctrl+C. Never publish or forward it. No services installed.

Plain INTERCAL or opt-in synthetic extension autoload (see [compiler autoload](compiler-autoload.md)). Compile or Run explicitly (Ctrl+Enter), pass standard
input in WIMP mode, see compiler diagnostics, stdout and stderr separately.
Stop requests cancel the matching job; one active job at a time. Edited
source invalidates previous results. Optional compile-on-edit uses a 120 ms synthetic / 250 ms plain debounce; superseded compilations receive Stop requests and stale responses are discarded. Editing never runs programs. Timings are returned in milliseconds
and first program stdout is measured separately in the API.

Each job runs the compiler and resulting program as ordinary local
processes under the current user, in a private temporary working directory.
No container, namespace, sandbox launcher or separate account is required.
Fixed arguments, minimal environment, resource/output/deadline limits,
process group cleanup, exact Host/Origin and a random per-server session
token remain. These limits are operational safeguards, not a security sandbox.
Programs have the filesystem and network access of the local user; compile
and run only trusted source. Never expose the IDE as a remote service.
Only the checked-in examples/ide/identity.json mock descriptor and exact fingerprint policy are accepted. No browser-supplied manifests, live providers, credentials, remote hosting or package provisioning. The fixture uses label 4800 within the reviewed extension range; its exact descriptor and fingerprint are fixed together.

## Reproduce acceptance

    python3 -m unittest discover -s tests -p test_local_ide.py -v
    python3 tests/ide_native.py --compiler /path/to/ick
    python3 tests/ide_browser.py --compiler /path/to/ick
    python3 tests/ide_browser.py --compiler /path/to/ick --benchmark --cold 3 --warm 5
    python3 tests/ide_backend_benchmark.py --compiler /path/to/ick --cold 3 --warm 5

The browser test requires Chromium and Python websockets (10.4 or newer), with a disposable profile and normal sandbox. The remote execution job on example-node has a 32-task cgroup limit; Chromium cannot launch there. Use a normal local session with sufficient capacity, not a sandbox or policy bypass. CI executes the same native and browser acceptance on a GitHub-hosted Ubuntu 22.04 runner with ordinary local compiler processes. Cold means fresh Runner/IDE session, not flushed OS caches. Warm means repeated jobs after warmup. Backend latency excludes HTTP and debounce; browser latency includes UI feedback. p95 uses nearest rank. No timing thresholds in CI.

Synthetic autoload now requires the native private-prelink metadata compiler; see [compiler autoload](compiler-autoload.md). Plain compilation remains available on stock compilers.

Synthetic compilations on the fixed rootless toolchain use fast GCC settings and may reuse one exact-source executable in memory. A fresh native execution still occurs on every explicit Run. See the compiler autoload contract for cache limits and invalidation.
