"""Opt-in C-INTERCAL 0.29/0.30 compiler frontend for synthetic NEXT calls.

The native parser supplies references via compile-only external-mode C.
Never compile or execute the probe output; final compilation uses original source.
"""
import re
from pathlib import Path
import intercaller as ic

MAX_PROBE = 4 * 1024 * 1024
# Match C comments and literals before inspecting emitted statements.
C_TEXT = re.compile(r'/\*[\s\S]*?\*/|//[^\n]*|"(?:\\[\s\S]|[^"\\])*"|'
                    r"'(?:\\[\s\S]|[^'\\])*'")
NEXT = re.compile(r"(?m)^[ \t]*ick_dogoto\(([0-9]{1,5})U,ick_lineno,1\);")
DEFINITION = re.compile(r"(?m)^[ \t]*ick_labeledblock\(([0-9]{1,5})U,\{")
REVERSE = re.compile(r"(?m)^[ \t]*ick_do(?:come|next)fromif\(([0-9]{1,5})U,ick_lineno,")
IDENTITY = {"provider": "demo", "name": "identity", "label": 4800,
            "argument": {"register": ".1", "min": 1, "max": 100},
            "result": ".8", "permission": "read",
            "transport": {"type": "mock", "operation": "identity"}}

def in_range(label):
    return ic.EXTENSION_RANGE[0] <= label <= ic.EXTENSION_RANGE[1]

def needs_probe(source):
    """Negative-only lexical fast path, never selects a binding."""
    return "(" in source

def validate_probe_source(source):
    # -c embeds raw source in C comments on supported compilers. Reject
    # possible breakout/splice before interpreting generated C as metadata.
    if "*/" in source.replace("\r", "") or "\\" in source or "??/" in source:
        raise ValueError("Autoload probe cannot safely represent C comment terminators or splices")

def inspect_probe(path):
    with Path(path).open("rb") as f:
        raw = f.read(MAX_PROBE + 1)
    if len(raw) > MAX_PROBE:
        raise ValueError("Autoload probe exceeds limit")
    text = raw.decode("latin-1")
    code = C_TEXT.sub(lambda m: "\n" * m[0].count("\n") or " ", text)
    if not re.search(r"(?m)^#define ICK_EC 1$", code) or "void ick_main(void)" not in code:
        raise ValueError("Unsupported C-INTERCAL autoload probe format")
    definitions = {int(x) for x in DEFINITION.findall(code)}
    calls = {int(x) for x in NEXT.findall(code)}
    reverse = {int(x) for x in REVERSE.findall(code)}
    table = re.search(r"ick_ec_var ick_ec_vars\[\]=\{([\s\S]*?)\};", code)
    if table is None:
        raise ValueError("Unsupported C-INTERCAL external register table")
    registers = {int(x) for x in re.findall(r"\{ick_ONESPOT,([0-9]{1,5}),[0-9]+\}", table[1])}
    return definitions, calls, reverse, registers

def synthetic_registry(manifest, lock, policy):
    functions = ic.registry([manifest])
    if functions != [IDENTITY]:
        raise ValueError("Unexpected synthetic descriptor")
    locked = ic.read_json(lock)
    expected = {"version": 1, "labels": {"4800": ic.fingerprint(IDENTITY)}}
    if locked != expected or type(locked.get("version")) is not int:
        raise ValueError("Synthetic descriptor lock mismatch")
    grants = ic.policy(policy)
    return functions, grants

def resolve(definitions, calls, reverse, registers, functions, grants):
    missing = calls - definitions
    labels = sorted(x for x in missing if in_range(x))
    if not labels:
        return []
    by_label = {f["label"]: f for f in functions}
    for label in labels:
        if label not in by_label:
            raise ValueError(f"Unknown Intercaller extension label ({label})")
        if grants.get(str(label)) != ic.grant_for(by_label[label]):
            raise ValueError(f"Missing or changed explicit grant for ({label})")
    if missing - set(labels):
        raise ValueError(f"Unresolved ordinary NEXT label ({min(missing - set(labels))})")
    if reverse - definitions:
        raise ValueError("Unresolved reverse control-flow label in autoload program")
    required = {1, 8, 9, 10}
    if not required <= registers:
        raise ValueError("Synthetic ABI requires referenced registers: " +
                         ", ".join("." + str(n) for n in sorted(required - registers)))
    return [by_label[label] for label in labels]
