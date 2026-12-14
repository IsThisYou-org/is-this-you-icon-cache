"""Icons declared by a web app manifest.

`src` is resolved against the manifest URL. `purpose` is a space-separated list;
a missing or empty purpose means `any`. Icons that include `any` are the normal
candidates. An icon that is only `monochrome` is never used. An icon that is only
`maskable` is used when the manifest has no usable `any` icon. `sizes` then orders
the chosen icons so a larger declared icon comes first. The bytes are still checked
later; a declared size is not trusted as the image size.
"""

import json
import re

from page import https_icon_url

_SIZE = re.compile(r"(\d+)x(\d+)")


def _declared_area(sizes: str) -> int:
    best = 0
    for part in sizes.lower().split():
        match = _SIZE.fullmatch(part)
        if match is None:
            continue
        width = int(match.group(1))
        height = int(match.group(2))
        if width > 0 and height > 0:
            best = max(best, width * height)
    return best


def _purposes(value) -> frozenset[str]:
    """Purpose tokens. A missing or blank value means `any`."""
    if not isinstance(value, str) or not value.strip():
        return frozenset({"any"})
    tokens = frozenset(part for part in value.lower().split() if part)
    return tokens or frozenset({"any"})


def _role(purposes: frozenset[str]) -> str | None:
    """`any`, `maskable`, or None when the icon must not be used."""
    if "any" in purposes:
        return "any"
    if purposes == frozenset({"maskable"}):
        return "maskable"
    return None


def _ordered(ranked: list[tuple[int, int, str]]) -> list[str]:
    ranked.sort(key=lambda item: (-item[0], item[1]))
    found: list[str] = []
    for _, _, url in ranked:
        if url not in found:
            found.append(url)
    return found


def manifest_icons(body: bytes, manifest_url: str) -> list[str]:
    """HTTPS icon URLs from `icons`, largest declared `sizes` first.

    A body that is not a manifest object yields no URLs. SVG icons are skipped.
    Only-`monochrome` icons are skipped. Only-`maskable` icons are returned when
    nothing with purpose `any` can be used. The caller applies its own limit to
    this ordered list.
    """
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return []
    if not isinstance(payload, dict):
        return []
    icons = payload.get("icons")
    if not isinstance(icons, list):
        return []
    usable: list[tuple[int, int, str]] = []
    maskable: list[tuple[int, int, str]] = []
    for index, item in enumerate(icons):
        if not isinstance(item, dict):
            continue
        src = item.get("src")
        if not isinstance(src, str):
            continue
        kind = item.get("type")
        if isinstance(kind, str) and "svg" in kind.lower():
            continue
        url = https_icon_url(manifest_url, src)
        if url is None:
            continue
        role = _role(_purposes(item.get("purpose")))
        if role is None:
            continue
        sizes = item.get("sizes")
        area = _declared_area(sizes) if isinstance(sizes, str) else 0
        (usable if role == "any" else maskable).append((area, index, url))
    if usable:
        return _ordered(usable)
    return _ordered(maskable)
