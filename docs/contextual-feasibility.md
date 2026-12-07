# Contextual syntax feasibility (experimental; incomplete)

This is a native compiler experiment, not the contextual library or an ABI.
It performs no provider calls and grants no permissions. Do not use these
examples as an authorization mechanism or as a library implementation.

The checked-in pin is `306ab19bb46a3a9223ede561295b8cbb74d40dd7`.
Build it with `ci/build-native-toolchain.sh` and run:

    python3 tests/contextual_native.py --compiler /path/to/bin/ick

The tests compile with `-a -b` and execute in a temporary directory. Each
requested spelling, including the combined spelling, is individually created
and executed with a no-op routine. This demonstrates syntax acceptance only:
it does not establish meaning, composability, operand validation, or policy.
The tests also show computed CREATE replacing the same `CHIME OK` template
with two routines, nested value STASH/RETRIEVE, independent register restoration, and an overloaded variable
whose binding is restored by RETRIEVE. The exact native numeral output is
checked. These examples do not establish reentrancy or error-path restoration.

## Integration constraints

* The existing allocation is an Intercaller convention, not an upstream
  reservation: LCD-Sound owns 4000–4099, AgentOps 4100–4199, demo 4800–4899,
  and MCP 4900–4999. The active LCD functions use 4001–4003, and demo identity
  uses 4800. Even though no checked-in LCD function currently uses 4000, the
  published provider range permits it. Reserving 4000 for an initializer
  therefore requires an explicit compatible allocation decision and collision
  enforcement; silently redefining it would conflict with issue #3. Local
  labels and external libraries also need collision checks. Existing 4800
  autoload behavior must remain intact.
* Native metadata version 1 exports definitions, NEXT and other targets, and
  scalar register numbers; it does not expose CREATE templates or operand
  expressions. It cannot by itself establish template ambiguity, normalized
  token collisions, or static numeric literal validation. A source scanner
  posing as another INTERCAL parser would violate the approved scope.
* Native CREATE matches templates at runtime. A newer equivalent template
  replaces the old binding; STASH/RETRIEVE preserves operand overload rules,
  but does not by itself restore a CREATE binding. Context restoration therefore
  needs an explicitly tested synchronization strategy. Native overload reverse
  assignment can target expressions and constants; any design must prevent
  accidental literal mutation and validate variable values before effects.
* The current synthetic autoloader selects only identity from an exact manifest,
  lock and read grant. It neither resolves this library nor authorizes the
  proposed screens and sounds. A provider integration must preserve those
  existing contracts and prove deny/revoke behavior before invoking effects.

No authoritative contextual registry, stable contextual assignments,
initializer, context stacks, screen/sound implementation, static collision
checker, or provider-failure handling is delivered by this experiment. The
requested full acceptance, including automatic integration with the IDE and
ordinary programs, remains open. The pinned compiler is unchanged.
