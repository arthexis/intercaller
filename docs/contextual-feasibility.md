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

No contextual initializer, context stacks, screen/sound implementation,
complete static collision checker, or provider-failure handling is delivered
by this experiment. The registry below records proposed version 1 assignments;
it is not integrated with a library or the compiler. The
requested full acceptance, including automatic integration with the IDE and
ordinary programs, remains open. The pinned compiler is unchanged.

## Registry and explicit realignment experiment

`contextual/registry-v1.json` records the initial synthetic vocabulary and
namespace-local numeric IDs. `contextual_registry.py` validates this data and
provides deterministic canonical serialization. Its initializer allocation
(4200) and test slots (4290–4299) are proposed library allocations within the
currently unallocated range, not implemented entry points or claims that local
programs cannot use them. The existing published provider allocations and
(4800) identity are unchanged. Callers must supply discovered occupied labels
to validation; this module does not automatically inspect a program, system
libraries, or provider manifests. No generated INTERCAL library is delivered.
IDs are stable within registry version 1, with separate namespaces; the registry
contains no target IDs because numeric targets remain to be designed.

The validator rejects duplicate JSON keys, IDs within a namespace, duplicate or
reserved uppercase symbols, malformed symbols, and conflicting declared labels.
It does not establish native lexical equivalence for all INTERCAL spellings,
validate CREATE template ambiguity, check source literals, or enforce runtime
values. Those require compiler metadata or native runtime validation; this
registry is not a source parser or a security boundary. Entries do not confer
permissions. Future integration must still use manifest, lock, and policy checks.

`tests/contextual/realign.i` checks a narrow successful-path technique: it
STASHes a context register, binds `CHIME OK` to another routine, RETRIEVEs the
register, then explicitly CREATEs the original binding. Output distinguishes
both routines and the restored value. This is not yet a general REALIGN routine,
reentrancy proof, composite instruction, or failure-path restoration. There is
still no contextual provider integration or policy-denial acceptance.

## Declared template collision checks

`contextual_templates.py` compares explicit template declarations, normalizing
whitespace and retaining the native scalar, array-element, whole-array and other-expression
operand classes. For example, `['ADDRESS', ('scalar',)]` represents one
scalar operand. `check_collisions` rejects equivalent declared signatures; it
does not discover templates in source or libraries, check native lexical
validity, or prove that an incomplete list is safe. Callers must enumerate all
coexisting templates, including those in external libraries. The native
`template_collision.i` experiment checks that a whitespace-only difference
rebinds the same template. This check does not implement contextual operations,
restore bindings, or authorize effects.

The four declaration classes correspond to US_SCALAR, US_ELEM, US_ARRVAR
and US_EXPR in the pinned compiler prunknownstr implementation. This
subset is a declaration convention, not a complete native lexical model.

## First native synthetic domain library

The opt-in [synthetic domain library](../contextual/README.md) now demonstrates persistent ENTER, single-operation WITHIN, and explicit computed CREATE realignment on the successful synthetic path. The original feasibility experiments remain separate. No generalized context library, autoload admission or provider authorization is implied.
