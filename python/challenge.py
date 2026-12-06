"""Bot-challenge responses are misses, and their bodies are never parsed."""

_BLOCKED_STATUS = frozenset({403, 429, 503})


def header_value(headers, name: str) -> str:
    if not headers:
        return ""
    wanted = name.lower()
    pairs = headers.items() if hasattr(headers, "items") else headers
    for key, value in pairs:
        if str(key).lower() == wanted:
            return "" if value is None else str(value)
    return ""


def is_challenge(status: int, headers) -> bool:
    mitigated = header_value(headers, "cf-mitigated").strip().lower()
    if mitigated == "challenge":
        return True
    return status in _BLOCKED_STATUS
