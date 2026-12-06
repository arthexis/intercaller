# Optional persistent native dispatch (Linux)

Generate and compile with the existing C-INTERCAL ABI:

```sh
python3 intercaller.py generate providers/demo.json --policy policy.json --persistent -o bindings.c
ick -b -e examples/identity.i bindings.c
python3 session_runtime.py --persistent --manifest providers/demo.json --policy policy.json -- ./examples/identity +wimpmode
```

Use the actual executable path produced by ick. The policy must contain
the exact existing fingerprint grants. The opt-in applies to generation
and launch; the default generated bindings and launcher behavior are
unchanged. No fallback to the fork/exec bridge on failure.

The native bridge uses the existing private inherited AF_UNIX
SOCK_SEQPACKET channel (serial calls only), a bounded ASCII JSON request
with the full registered descriptor, uint32 value, random nonce, and
canonical policy path. The launcher matches the policy path, checks the
exact registry descriptor, and re-reads grants on each invocation.
Scalar mock/CLI/LCD/AgentOps calls reuse the existing dispatcher; structured
calls reuse the same session resources, endpoint pool and lifecycle.
External subprocess providers retain their existing bounds, so this
removes the Python interpreter launch, not provider-specific work.

The bridge validates the response nonce, canonical shape and numeric
bounds. Timeout or malformed/ambiguous response shuts down the private
channel; no retry or replay. No listener, new identity, service, grants,
or deployment. Same-UID compiled code is trusted, not a security sandbox.
The native bridge uses Linux getrandom and MSG_NOSIGNAL. No claim of
parallel call support, portability to non-Linux platforms, or an
upstream compiler change.

The endpoint pool is initialized lazily on the first MCP transport call.
Scalar-only sessions do not import the MCP client stack. See
[measured comparisons](../benchmarks/results/README.md) for timings.
