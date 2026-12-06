"""Resolve synthetic extensions from versioned native parser metadata."""
import intercaller as ic

IDENTITY = {"provider": "demo", "name": "identity", "label": 4800,
            "argument": {"register": ".1", "min": 1, "max": 100},
            "result": ".8", "permission": "read",
            "transport": {"type": "mock", "operation": "identity"}}

def in_range(label):
    return ic.EXTENSION_RANGE[0] <= label <= ic.EXTENSION_RANGE[1]

def needs_probe(source):
    """Negative-only lexical fast path; never selects a binding."""
    return "(" in source

def parse_metadata(raw):
    obj = ic.parse(raw)
    keys = ("definitions", "next", "other_targets", "onespots", "twospots")
    if (type(obj) is not dict or set(obj) != {"version", *keys} or
            type(obj["version"]) is not int or obj["version"] != 1):
        raise ValueError("Unsupported native syntax metadata version")
    for key in keys:
        values = obj[key]
        if (type(values) is not list or len(values) > 65535 or
                any(type(x) is not int or not 1 <= x <= 65535 for x in values) or
                values != sorted(set(values))):
            raise ValueError("Invalid native syntax metadata: " + key)
    return tuple(set(obj[key]) for key in keys[:4])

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
    if any(in_range(x) for x in reverse - definitions):
        raise ValueError("Unresolved reverse/non-NEXT extension label")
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


def native_identity_source(functions, grants):
    """Pure mock specialization; no external provider or subprocess.
    Authority is revalidated before every job; the job gets a private snapshot.
    """
    if functions != [IDENTITY] or grants.get("4800") != ic.grant_for(IDENTITY):
        raise ValueError("Unexpected synthetic selection or grant")
    return """#include <ick_ec.h>
ICK_EC_FUNC_START(intercaller_4800)
{
    unsigned value, valid;
    ick_linelabel(4800);
    value = ick_getonespot(1);
    valid = value >= 1 && value <= 100;
    ick_setonespot(8, valid ? value : 0);
    ick_setonespot(9, valid ? 0 : 1);
    ick_setonespot(10, 0);
    ick_resume(1);
}
ICK_EC_FUNC_END
"""
