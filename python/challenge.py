"""Decide whether an origin response is an icon, a block, or a failure.

A Cloudflare challenge, or an HTTP 403, 429 or 503, is a block. The body is not an icon page.
"""

_REDIRECTS = {301, 302, 303, 307, 308}


def classify_response(status: int, headers) -> str:
    """Return ok, blocked, redirect, absent, or temporary.

    `headers` is an iterable of (name, value) pairs. Names are compared case-insensitively.
    """
    for name, value in headers:
        if name.lower() == "cf-mitigated" and value.strip().lower() == "challenge":
            return "blocked"
    if status in (403, 429, 503):
        return "blocked"
    if status in _REDIRECTS:
        return "redirect"
    if 200 <= status < 300:
        return "ok"
    if status == 408:
        return "temporary"
    if 400 <= status < 500:
        return "absent"
    return "temporary"
