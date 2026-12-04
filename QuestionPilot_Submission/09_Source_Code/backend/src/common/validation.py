"""Small request-body validator (Implements F-46).

A spec maps a field name to a dict with: type (str|int|number|bool|list|dict), required, min, max
(length for str/list, value for int/number), enum, pattern, items (spec for list items), nullable.
"""
import re

from .errors import bad_request

_TYPES = {"str": str, "int": int, "number": (int, float), "bool": bool, "list": list, "dict": dict}


def validate(body, spec: dict, allow_unknown=False) -> dict:
    if not isinstance(body, dict):
        raise bad_request("Request body must be a JSON object")
    out = {}
    for name, rule in spec.items():
        if name not in body or body[name] is None:
            if body.get(name, 0) is None and rule.get("nullable"):
                out[name] = None
                continue
            if rule.get("required"):
                raise bad_request(f"'{name}' is required", field=name)
            continue
        out[name] = _check(name, body[name], rule)
    if not allow_unknown:
        unknown = sorted(set(body) - set(spec))
        if unknown:
            raise bad_request(f"Unknown field(s): {', '.join(unknown)}", fields=unknown)
    return out


def _check(name, value, rule):
    t = rule.get("type", "str")
    py = _TYPES[t]
    if t in ("int", "number") and isinstance(value, bool):
        raise bad_request(f"'{name}' must be a {t}", field=name)
    if not isinstance(value, py):
        raise bad_request(f"'{name}' must be of type {t}", field=name)
    if t == "str":
        value = value.strip()
        _range(name, len(value), rule, "length", "characters")
        if "pattern" in rule and not re.fullmatch(rule["pattern"], value):
            raise bad_request(f"'{name}' has an invalid format", field=name)
    elif t in ("int", "number"):
        _range(name, value, rule, "value", "")
    elif t == "list":
        _range(name, len(value), rule, "length", "items")
        if "items" in rule:
            value = [_check(f"{name}[{i}]", v, rule["items"]) for i, v in enumerate(value)]
    if "enum" in rule and value not in rule["enum"]:
        raise bad_request(f"'{name}' must be one of: {', '.join(map(str, rule['enum']))}", field=name)
    return value


def _range(name, v, rule, what, unit):
    if "min" in rule and v < rule["min"]:
        raise bad_request(f"'{name}' {what} must be at least {rule['min']} {unit}".strip(), field=name)
    if "max" in rule and v > rule["max"]:
        raise bad_request(f"'{name}' {what} must be at most {rule['max']} {unit}".strip(), field=name)


EMAIL_RE = r"[A-Za-z0-9._%+\-']+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"
CATEGORIES = ["security", "privacy", "infrastructure", "legal", "hr", "general"]
EXPERTISE = ["security", "privacy", "infrastructure", "legal", "hr"]
