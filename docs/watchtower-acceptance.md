# P4c — Watchtower interoperability and read-only acceptance plan

This is a repository-only compatibility increment. No live Watchtower MCP
request, credentials, deployment, scope change, or real tool invocation is
authorized by this change. The synthetic gateway is not a copy of production
or evidence of operational latency/availability.

## Reviewed source contracts

- [Gateway ingress and catalog](https://github.com/arthexis/gway-remote/blob/main/gway_remote/mcp_bearer_gateway.py): public endpoint /mcp, explicit 2025-03-26 legacy and 2026-07-28 modern protocol, JSON responses, no client-supplied Origin or private caller-scope assertion. Request <=64 KiB, response <=256 KiB. Gateway independently checks bearer, required scope, node eligibility and provider routing; per-tool securitySchemes is mirrored into _meta.
- [Backend HTTP contract](https://github.com/arthexis/gway-remote/blob/main/gway_remote/mcp_http.py): legacy negotiation, modern per-request metadata, text content containing serialized JSON from tool calls, provider errors with isError.
- [Federated catalog](https://github.com/arthexis/gway-remote/blob/main/gway_remote/mcp_federated_catalog.py) and [scope classification](https://github.com/arthexis/gway-remote/blob/main/gway_remote/mcp_tool_scope.py): provider aliases and node routing are gateway-owned. Missing/ambiguous read hints are execute-required. No route or node scope can be established by an Intercaller manifest.
- [Operator bearer workflow](https://github.com/arthexis/gway-remote/blob/main/docs/mcp-authentication.md) and [OAuth refresh](https://github.com/arthexis/gway-remote/blob/main/docs/mcp-oauth-refresh.md): the existing gateway validates gway:read or gway:execute credentials; console bearer or valid access token is distinct from a refresh token. No new authentication system, permissions, credential issuance or rotation is implied. Intercaller never receives an OAuth refresh token.
- [Watchtower-local Odoo reads](https://github.com/arthexis/gway-remote/blob/main/docs/operations/watchtower-local-odoo.md): do not override routing, pass a synthetic node target or assume a staged local Odoo socket is active. Leave node omitted where the published schema makes it optional. A live read can go through the existing route.

Connector-declared schemas reviewed for agentops__status, odoo__crm_stage_list,
odoo__crm_opportunity_search, lcd_sound__lcd and lcd_sound__sound. The LCD
tools are execute-scoped even when action=status. Never grant them in the
read-only plan. Fixture-only status calls test their schema and denied
authorization; they do not send sound or modify a display. Odoo fixture
records are invented and not a promise of the production response shape.

## Generic compatibility changes

The client supports legacy explicit HTTP revision 2025-03-26 without changing
existing locks; modern 2026-07-28 remains explicit. Bounded JSON HTTP body
limit is 256 KiB, aggregate per call 512 KiB, catalog up to 512 tools;
stdio framing and SSE limits remain unchanged. These are hard limits,
not evidence that every deployed catalog fits. Existing five-second call
budget is unchanged; the gateway may wait up to 30 seconds, so field latency
may require a later reviewed deadline/ABI increment. Never retry automatically.

Schema validation accepts a deliberately restricted anchored ASCII pattern
subset: literal atoms, ASCII character classes, ASCII digit escape, fixed
or bounded quantifiers, at most one variable repetition, max width 4096,
max pattern length 256. No arbitrary regex, groups, lookarounds, unbounded
quantifiers, alternation, patternProperties or references. This handles
the inspected node, ticket and date patterns. Scope and annotation changes
invalidate new locks; pre-existing locks without those declarations remain
compatible when the server does not advertise them. A newly advertised
authorization declaration is drift requiring review. Security scheme scope
strings are opaque to the generic client; the operator must compare the
exact advertised required scopes with the intended credential. Local grants
cannot override server authorization. HTTP 401/403 is denied, not retried.

The parse_json resource helper explicitly decodes a reviewed JSON Pointer to
a bounded JSON text object/array, preserving the endpoint provenance in a
new resource handle. No automatic interpretation of arbitrary text, no
schema or capability escalation, no dynamic argument execution. Use
/content/0/text to select the MCP text block and then review the actual JSON
shape before adding further projections. Duplicate keys and malformed JSON
are rejected.

## Separate field acceptance — NOT executed

1. Obtain explicit approval for a bounded read-only field run from the
   existing eligible execution environment. Confirm the current deployed
   gateway route and TLS trust with existing operator records; use
   https://example.invalid/mcp only. No redirects, self-signed TLS
   bypass, alternate backend bearer, private assertion header, or node SSH
   fallback. Do not make new deployments or change server state.
2. Reuse an existing authorized read-only access token or operator bearer
   if available. If none exists, stop; a separate authorized operator can
   use the canonical Watchtower bearer workflow documented above. Never
   extract a token from ChatGPT, existing service configs or credential
   databases. Do not silently use execute scope for this test. Create a
   private directory on the authorized client (0700) and use the generic
   credential_store.py interactive command to place the token in a 0600 file.
   Use --replace only for explicitly approved rotation. No secrets in argv,
   environment variables, stdout, transcripts, Git, logs, or issue comments.
   The helper assumes trusted ancestor directories and same-UID processes.
   It does not acquire, refresh or revoke tokens.
3. Copy examples/watchtower/endpoint.json into the private directory and
   replace the example.invalid URL with the approved endpoint and
   REVIEW_REQUIRED with the actual owner-private token file path.
   Review examples/watchtower/read-selection.json. The read scope test only
   selects agentops__status (explicit example-node) and odoo__crm_stage_list
   (limit=1, node omitted). Do not select LCD-Sound status, opportunity
   records, execute tools, customer data, or other tools. Initial discovery
   launches no tool calls. A 401/403, unknown tool, missing scope, drift,
   unsupported schema, large catalog or timeout is a stop condition.
4. Create a reviewed lockfile using:
      /usr/bin/python3 mcp_stdio.py --endpoint endpoint.json --select read-selection.json --output watchtower-lock.json
   Inspect exact tool names, input schema, readOnlyHint=true, no destructive
   hint, and OAuth scope exactly gway:read in every selected contract.
   Do not trust local classification alone. Verify optional node fields and
   exact approved presets. No automatic execution grant is written.
   Review the lock fingerprint output, then explicitly write the existing
   policy JSON with read grants for precisely the two approved labels.
5. Generate bindings and compile a temporary native program, declaring
   registers :1/:8 and .9/.10. Each approved read is invoked once, checking
   .9 before using the handle. Use only reviewed parse_json and scalar
   projection helpers to validate a sanitized count/admission indicator if
   the actual response shape permits. Never print record contents or raw
   response text. If projection is unknown, report only call/shape status;
   do not widen the call. Use the private session launcher, no deployment.
6. Record exact revision, protocol, scope classification, call count,
   timings, status codes, sanitized shape evidence, and any blockers in
   epic #1. Do not report a successful fixture as live acceptance. Stop
   on timeout, scope denial, schema drift, provider unavailable or ambiguous
   result; no automatic retry, permission widening or credential changes.
   Delete temporary lock/build/policy and result handles on exit; preserve
   the preexisting credential according to its owner lifecycle. Do not
   revoke or rotate a credential used by other clients.

The current synthetic tests exercise a 155-tool unpaginated catalog, both
protocol revisions, bounded pattern validation, metadata drift, read-only
status and stage-list results, execute-scoped LCD status denial with a fake
read credential, and success with a separate fake execute credential.
Native INTERCAL calls run exclusively on loopback fixtures. No dependency
on GWay code is added to the generic runtime.
