"""Collision checks for explicitly declared native CREATE templates.

This is not an INTERCAL source scanner. Callers must supply every template
that can coexist, represented as alternating literal text and operand kinds.
"""
import re

OPERANDS = frozenset({'scalar', 'array-element', 'array-variable', 'expression'})


def signature(parts):
    """Return a whitespace-insensitive signature for a declared template.

    Operand kinds are tuples such as ('scalar',); literal fragments are strings.
    CREATE matches scalar, array-element, whole-array and other-expression operands separately.
    """
    if not isinstance(parts, (list, tuple)) or not parts:
        raise ValueError('empty template')
    result = []
    literal = ''
    for part in parts:
        if isinstance(part, str):
            if not re.fullmatch(r'[A-Z\s]*', part, flags=re.ASCII):
                raise ValueError('invalid literal fragment')
            literal += re.sub(r'\s+', '', part, flags=re.ASCII)
        elif (isinstance(part, tuple) and len(part) == 1
              and isinstance(part[0], str) and part[0] in OPERANDS):
            if not literal:
                raise ValueError('operands need a preceding literal')
            result.extend((literal, part))
            literal = ''
        else:
            raise ValueError('invalid template part')
    if literal:
        result.append(literal)
    if not result:
        raise ValueError('empty template')
    return tuple(result)


def check_collisions(templates):
    """Reject duplicate signatures among named, explicitly declared templates."""
    seen = {}
    for name, parts in templates:
        key = signature(parts)
        if key in seen:
            raise ValueError(f'CREATE template collision: {seen[key]} and {name}')
        seen[key] = name
