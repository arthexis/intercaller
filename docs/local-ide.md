# Local browser IDE (first #12 increment)

Linux only. Run as a regular local user from the reviewed checkout:

    python3 local_ide.py
    python3 local_ide.py --compiler ~/.local/intercaller-toolchain/current/bin/ick

Install C-INTERCAL and Bubblewrap using your ordinary administrator-managed
package or pinned toolchain workflow. The server chooses an ephemeral port
on 127.0.0.1 only and prints a local URL. Open it on the same computer; stop
the server with Ctrl+C. Never publish or forward it. No services installed.

Plain INTERCAL only. Compile or Run explicitly (Ctrl+Enter), pass standard
input in WIMP mode, see compiler diagnostics, stdout and stderr separately.
Stop requests cancel the matching job; one active job at a time. Edited
source invalidates previous results. Timings are returned in milliseconds
and first program stdout is measured separately in the API.

A job uses a private temporary directory and a new Bubblewrap namespace
without host networking, home, project or credential mounts; the trusted
system /usr and library directories and optional pinned compiler are read-only.
Fixed arguments, stripped environment, resource/output/deadline limits,
process group cleanup, exact Host/Origin and random per-server session token.
Isolation is mandatory; an unavailable namespace or tool fails closed.
This is not a hardened multi-tenant sandbox: trusted local OS/system
toolchain assumed, no cgroup storage/process accounting, no root use.
Do not run untrusted workloads on a sensitive machine. No external
extension bindings, credentials, remote providers, remote hosting or
package provisioning.

Next: deterministic browser and isolation acceptance, debounced compile-on-edit
with cancellation, checked-in synthetic bindings, performance sampling,
reviewed diagnostics locations and additional resource-boundary testing.
