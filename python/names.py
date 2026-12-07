"""LDH DNS name checks.

Callers normalise the name before they ask: lowercase, punycode (A-labels), no trailing dot.
This module rejects anything else. A trailing dot is not a root-relative form; it is just invalid.
"""

import re

_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_MAX_LENGTH = 253


def is_valid_dns_name(name: str) -> bool:
    """True for a lowercase LDH name with no trailing dot."""
    if not isinstance(name, str) or not name or len(name) > _MAX_LENGTH:
        return False
    if name.endswith(".") or name.startswith("."):
        return False
    return all(_LABEL.fullmatch(label) is not None for label in name.split("."))
