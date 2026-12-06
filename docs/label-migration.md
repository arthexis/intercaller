# Intercaller label migration (#19)

4000–4999 is an Intercaller convention, not an upstream compiler reservation.
The stable allocation table is in intercaller.py; 4200–4799 are unallocated.

| Provider | Old labels | New labels | Mapping |
|---|---|---|---|
| LCD-Sound | 15000–15099 | 4000–4099 | subtract 11000 |
| AgentOps | 15100–15199 | 4100–4199 | subtract 11000 |
| Demo | 15800–15899 | 4800–4899 | subtract 11000 |
| MCP tool | 16000–16079 | 4900–4979 | subtract 11100 |
| MCP resource | 16080–16099 | 4980–4999 | subtract 11100 |

Explicitly review each foreign call reference (including demo (15800) → (4800)); do not replace arbitrary literals, comments or local labels. Change the corresponding manifest label and generated MCP tool name mcp_LABEL, retaining endpoint, reviewed schemas, presets, and permission. Review migrated lock against prior exact tool contract and regenerate bindings. Old manifests and previous locks are rejected; old grant keys and old descriptor fingerprints cannot authorize migrated calls. Generate new fingerprints, explicitly approve intended grants and rebuild programs; never auto-copy grant authority. Existing installed releases stay unchanged until separately approved migration/deployment. No aliases or automatic compiler discovery in this increment.

The pinned Debian ARM64 C-INTERCAL toolchain audit found 58 syslib definitions in 1000–1999 and 225 floatlib definitions in 5000–5693, none in 4000–4999. Continue to provide --reserved-label for local/library definitions conflicting with selected manifest bindings; compiler autoload must detect definitions and references before binding, reject unknown labels, and never grant permissions, install dependencies or call providers on import. Historical benchmark results remain historical; new benchmark source uses the migrated demo label.

Native library regression: run `sh tests/native_labels.sh`. For a rootless pinned compiler, set INTERCALLER_TEST_ICK_INCLUDE and INTERCALLER_TEST_ICK_LIB to its abcess.h and libick.a directories. On Debian package installations the test discovers these paths via dpkg. Floatlib is translated by ick and its generated C is compiled at O0 for a bounded compatibility test.

The next increment adds the explicit synthetic [compiler autoload frontend](compiler-autoload.md).
