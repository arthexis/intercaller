# Intercaller ABI and manifest v1 spike

See epic #1. Intercaller is a general manifest-to-INTERCAL FFI; GWay is a consumer, not a dependency.

The first increment intentionally accepts strict JSON (also a YAML subset), no external dependencies, and only a read-only identity mock. No CLI or MCP execution yet. Provider ranges: LCD-Sound 5000–5099, AgentOps 5100–5199, demo 5800–5899. Future ranges require registry review. Reject duplicates and unrecognized keys. These allocations are provisional until linked-library collision tests pass.

Inputs and scalar outputs use .1–.8 or :1–:8. Output must be distinct from input. .9 is status (0 success, 1 invalid argument), .10 provider detail (0 for mock); :9 correlation and :10 session-local result handle reserved. All registers accessed by C must be declared by mentioning them in INTERCAL source. IGNORE on output registers prevents writes; clients must not IGNORE ABI results. No Roman text in machine ABI. No promise of isolation from arbitrary compiled INTERCAL or C.

Generated labels are sorted. Native wrappers use C-INTERCAL external calls (-e), no compiler fork. CI must compile and run both valid and invalid calls. Reference: https://www.catb.org/esr/intercal/ick.htm#External-Calls

Next: transport-independent dispatch and bounded subprocess adapter (explicit argv, deadline, output cap, deny by default), then actual LCD-Sound CLI and AgentOps read adapters. General MCP client will negotiate version, support stdio and Streamable HTTP, enumerate tools with pagination, generate stable lockfile IDs and reject schema drift. Discovery does not grant permission. Keep secrets outside manifests, preserve existing authorization, distinguish timeout/unknown effects from failure, never retry ambiguous writes. Structured data and async receipts require session-local handle lifecycle. No deployment in this increment.
