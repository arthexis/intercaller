# P4b — Streamable HTTP and modern MCP compatibility

Endpoint lock files now accept either the existing stdio argv descriptor or:
```json
{"url":"https://example.invalid/mcp","timeout_ms":5000,"protocol":"2025-11-25","credential_file":"/absolute/private/bearer-token"}
```
The credential file reference is part of the reviewed endpoint fingerprint; token contents never enter manifests, generated C, JSON-RPC payloads or logs. Owner-only regular files (no final symlink, no group/other access, <=4 KiB) are read by the runtime. Parent directories and same-UID processes are trusted. TLS certificate/hostname verification uses system trust; no redirects, proxies, query strings, URL userinfo or remote plaintext HTTP. Literal loopback HTTP is supported for local fixtures. Token provisioning/refresh, OAuth discovery, interactive authorization, and custom CA handling are external/future work. No credentials in argv.

The Client uses the same send/receive transport boundary for stdio and HTTP. Legacy HTTP performs initialize, version negotiation, initialized notification, and propagates the session ID and version header. Logical sessions are retained within one launcher session across calls; each tool call rediscovers the catalog and validates locked contracts. DELETE on teardown is best effort and bounded; credential rotation invalidates the old logical session. Network requests are serial, bounded with socket timeouts and POSIX main-thread deadline; no replay or redirect. JSON and request-scoped SSE are supported; no GET subscription, resumable SSE or server-initiated requests. Disconnect/timeout does not establish backend outcome. StdIO behavior remains unchanged for existing locks. 

Modern compatibility is opt-in using protocol 2026-07-28 on HTTP or stdio endpoint descriptors. It uses server/discover and per-request _meta protocol/client capabilities, plus HTTP MCP-Protocol-Version, Mcp-Method and Mcp-Name headers, no initialize or session ID. Only complete results are accepted. MRTR input_required and unsupported extension results fail without replay; no implicit downgrade or auto-probe fallback. Cache hints are intentionally ignored to revalidate schemas. This is a bounded tools/list and tools/call subset, not full MCP conformance; subscription, tasks/extensions, x-mcp-header mapping and OAuth flows remain outside this increment.

Resource helpers in 16080–16099 add type (null=0,bool=1,integer=2,number=3,string=4,array=5,object=6), length (string Unicode code points, array items, object keys), subtree (new typed handle retaining endpoint provenance), alongside uint32 and release. JSON Pointer supports root empty pointer and escaped keys; no arbitrary dynamic argument construction yet. Existing fixed reviewed presets, policy fingerprint and schema locks remain. Use --previous to retain tool labels with same endpoint and contracts; protocol change requires separate review/recompile. 

Specification references:
- https://modelcontextprotocol.io/specification/2025-11-25/basic/transports
- https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http
- https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning
- https://modelcontextprotocol.io/specification/2026-07-28/server/discover

CI uses synthetic stdio/loopback HTTP servers and fixture-only bearer token, real compiled C-INTERCAL; no Watchtower call or deployment. TLS against a real endpoint requires separate field acceptance.
