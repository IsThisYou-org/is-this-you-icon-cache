"""Accept only names the caller has already normalised.

A name must be lowercase LDH (letters, digits, hyphens), already in punycode
when it is internationalised, with no trailing dot. Anything else is rejected.
"""

import re

_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def is_valid_name(name: str) -> bool:
    if not isinstance(name, str) or not name or len(name) > 253:
        return False
    if name.startswith(".") or name.endswith("."):
        return False
    labels = name.split(".")
    return all(_LABEL.fullmatch(label) is not None for label in labels)
