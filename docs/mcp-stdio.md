# P4a: MCP stdio tool interoperability

P4a implements the stateful initialize/initialized handshake family (2024-11-05 through 2025-11-25), including explicit version negotiation and paginated tools/list. The 2026-07-28 stateless protocol is not implemented yet. See the MCP specification revision and SDK compatibility guidance. Streamable HTTP, authentication and modern protocol support remain later increments.

## Review and compile

Use a trusted executable and explicit argv in endpoint.json:

    {"argv":["/absolute/path/to/server","argument"],"timeout_ms":5000}

Selection is an explicit map of tool names to operator-reviewed permissions and fixed JSON argument presets:

    {"echo":{"permission":"read","presets":{"1":{"value":41}}}}

    /usr/bin/python3 mcp_stdio.py --endpoint endpoint.json --select selection.json --output mcp-lock.json
    /usr/bin/python3 intercaller.py fingerprints mcp-lock.json

Requires Python jsonschema with Draft202012Validator (no separate referencing dependency) (Ubuntu python3-jsonschema). Discovery launches the configured server but never calls tools or creates execution grants. Review the generated lock, then write explicit descriptor-fingerprint grants in the existing policy format. Read/execute classifications are operator decisions, never inferred from tool descriptions or annotations. Do not pass secrets in argv or presets. The server runs with a minimal environment, no inherited session descriptor, no shell, and cwd /. Operator owns executable integrity; this is not a sandbox.

The generated provider manifest is the lockfile. New tools get sorted deterministic labels 16000–16079; pass --previous to extend an existing lock without renumbering its entries. Changes in input/output schemas, endpoint configuration and removal of locked tools fail closed. Discovery order does not affect labels. P4a uses one MCP provider manifest per registry; manually adding another endpoint requires a separately reviewed registry/label strategy.

Optional read-only resource helpers use labels 16080–16099, :1 handle input, :8 result, .9 status, .10 detail. A uint32 projection uses transport {"type":"mcp-resource","operation":"uint32","endpoint_sha256":"<canonical endpoint fingerprint>","pointer":"/structuredContent/value"}. Release uses {"type":"mcp-resource","operation":"release"}. Add reviewed helpers to the lock and grant explicitly; projection only reads matching endpoint resources. Values are uint32 or boolean; full tool result is stored in the typed session resource table with existing expiry and limits. Generic runtime string/array/JSON construction and retrieval remain later work.

Compile generated bindings and run via the existing session_runtime.py launcher. Each call starts a fresh bounded stdio server, negotiates, discovers and checks its selected schema again, validates exact reviewed arguments, invokes once, checks the result and stores an opaque 32-bit resource handle. A session handle can survive multiple native calls, but server-side state is not retained across tool invocations in P4a. Do not interpret successful tool calls as proof of backend effects beyond the returned result; timeout or failure may be ambiguous, and Intercaller never auto-retries. Tool errors are failed calls. No tool is invoked after observed schema drift or denied capability. No reverse sampling/elicitation/root access; unsolicited server requests receive method-not-supported. Discovery rejects list-changed notifications observed during listing.

Bounds: total 5 seconds maximum per stdio lifecycle, 64 KiB frame, 256 KiB cumulative stdout, 16 pages, 128 tools/messages. Stderr discarded. Schema dialect is bounded Draft 2020-12 object schemas; references (including local references) and regex constraints are rejected rather than fetching external schemas or running arbitrary regex. JSON argument presets support nested objects/arrays, validated before calling; output schema requires structuredContent. Generic arbitrary-schema compatibility and full content-block validation are not claimed. Server startup and same-UID trust constraints apply. CI uses a synthetic server only. No Watchtower connection, deployment, real external tool calls or mutations.
