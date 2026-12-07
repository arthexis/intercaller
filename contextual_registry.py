"""Validation and deterministic serialization of declared contextual vocabulary.

This module does not parse INTERCAL or grant access to any provider.
"""
import json
import re
from pathlib import Path

import intercaller

REGISTRY = Path(__file__).parent / "contextual" / "registry-v1.json"
NAMESPACES = {"domain", "channel", "behavior", "sound", "screen"}
# These words are operators in the proposed library, never operand symbols.
RESERVED = {"DO", "PLEASE", "CREATE", "STASH", "RETRIEVE", "NEXT", "RESUME",
            "ENTER", "ATTUNE", "ASSUME", "ADDRESS", "WITHIN", "THROUGH",
            "AS", "AT", "CHIME", "ANNOUNCE", "GIVE", "UP"}


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key: " + key)
        result[key] = value
    return result


def validate(data, occupied_labels=()):
    if not isinstance(data, dict) or set(data) != {"version", "initializer_label", "test_labels", "namespaces"}:
        raise ValueError("invalid registry fields")
    if type(data["version"]) is not int or data["version"] != 1:
        raise ValueError("unsupported registry version")
    labels = [data["initializer_label"]]
    if not isinstance(data["test_labels"], list):
        raise ValueError("invalid test labels")
    labels += data["test_labels"]
    if any(type(x) is not int or not 4200 <= x <= 4799 for x in labels):
        raise ValueError("label outside unallocated extension range")
    if len(labels) != len(set(labels)) or set(labels) & set(occupied_labels):
        raise ValueError("duplicate or occupied label")
    if any(start <= label <= end for label in labels for start, end in intercaller.RANGES.values()):
        raise ValueError("label overlaps a provider range")
    spaces = data["namespaces"]
    if not isinstance(spaces, dict) or set(spaces) != NAMESPACES:
        raise ValueError("invalid namespaces")
    # A symbol shared by namespaces would be ambiguous in a future CREATE
    # vocabulary even though integer IDs are deliberately namespace-local.
    all_symbols = set()
    for entries in spaces.values():
        if not isinstance(entries, list) or not entries:
            raise ValueError("empty or invalid namespace")
        ids = set()
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) != {"id", "symbol"}:
                raise ValueError("invalid entry")
            number, symbol = entry["id"], entry["symbol"]
            if type(number) is not int or not 1 <= number <= 65535 or number in ids:
                raise ValueError("invalid or duplicate namespace ID")
            if not isinstance(symbol, str) or not re.fullmatch(r"[A-Z][A-Z0-9]*", symbol):
                raise ValueError("invalid normalized symbol")
            if symbol in RESERVED or symbol in all_symbols:
                raise ValueError("reserved or duplicate symbol")
            ids.add(number)
            all_symbols.add(symbol)
    return data


def load(path=REGISTRY, occupied_labels=()):
    with Path(path).open(encoding="utf-8") as source:
        return validate(json.load(source, object_pairs_hook=_unique_object), occupied_labels)


def canonical(data):
    """Canonical bytes for a validated registry, independent of input ordering."""
    data = validate(data)
    normalized = {"version": data["version"], "initializer_label": data["initializer_label"],
                  "test_labels": sorted(data["test_labels"]), "namespaces": {
                      key: sorted(entries, key=lambda entry: entry["id"])
                      for key, entries in data["namespaces"].items()}}
    return (json.dumps(normalized, sort_keys=True, indent=2) + "\n").encode("ascii")
