"""Icons declared by a web app manifest.

`src` is resolved against the manifest URL. `sizes` orders the list so a larger
declared icon is kept when only some of them are fetched. The bytes are still
checked later; a declared size is not trusted as the image size.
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


def manifest_icons(body: bytes, manifest_url: str) -> list[str]:
    """HTTPS icon URLs from `icons`, largest declared `sizes` first.

    A body that is not a manifest object yields no URLs. SVG icons are skipped.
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
    ranked: list[tuple[int, int, str]] = []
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
        sizes = item.get("sizes")
        area = _declared_area(sizes) if isinstance(sizes, str) else 0
        ranked.append((area, index, url))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    found: list[str] = []
    for _, _, url in ranked:
        if url not in found:
            found.append(url)
    return found
