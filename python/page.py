"""Collect icon URLs from a fetched HTML page."""

import urllib.parse
from html.parser import HTMLParser

_ICON_RELS = {"icon", "apple-touch-icon", "apple-touch-icon-precomposed"}
_MAX_LINKS = 8


def icon_links(html: str, page_url: str) -> list[str]:
    """HTTPS icon URLs from ``rel=icon`` and apple-touch-icon links, largest declared size first."""
    parser = _IconParser()
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # noqa: BLE001 - a broken page has no icons; the well-known paths still run
        return []
    base = _https_base(parser.base_href, page_url)
    ranked = []
    for href, sizes in parser.found:
        url = https_url(href, base)
        if url is not None:
            ranked.append((declared_area(sizes), url))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return _dedupe(url for _area, url in ranked)[:_MAX_LINKS]


def https_url(href: str, base: str) -> str | None:
    if not href or href.strip().lower().startswith("data:"):
        return None
    absolute = urllib.parse.urljoin(base, href.strip())
    if len(absolute) > 2048:
        return None
    parts = urllib.parse.urlsplit(absolute)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        return None
    path = parts.path or "/"
    if path.lower().endswith(".svg"):
        return None
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))


def declared_area(sizes: str) -> int:
    best = 0
    for part in (sizes or "").lower().split():
        if part == "any":
            return 10**9
        width, separator, height = part.partition("x")
        if not separator or len(width) > 5 or len(height) > 5:
            continue
        if width.isdigit() and height.isdigit():
            best = max(best, int(width) * int(height))
    return best


def _https_base(base_href: str | None, page_url: str) -> str:
    if not base_href:
        return page_url
    joined = urllib.parse.urljoin(page_url, base_href)
    parts = urllib.parse.urlsplit(joined)
    if parts.scheme == "https" and parts.hostname:
        return joined
    return page_url


def _dedupe(urls) -> list[str]:
    seen = set()
    ordered = []
    for url in urls:
        if url in seen:
            continue
        seen.add(url)
        ordered.append(url)
    return ordered


class _IconParser(HTMLParser):

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.base_href = None
        self.found = []

    def handle_starttag(self, tag, attrs):
        attributes = {key.lower(): (value or "") for key, value in attrs}
        if tag == "base" and self.base_href is None:
            href = attributes.get("href", "").strip()
            if href:
                self.base_href = href
            return
        if tag != "link":
            return
        rels = set(attributes.get("rel", "").lower().split())
        if not rels & _ICON_RELS:
            return
        mime = attributes.get("type", "").lower().split(";", 1)[0].strip()
        if mime == "image/svg+xml":
            return
        href = attributes.get("href", "").strip()
        if href:
            self.found.append((href, attributes.get("sizes", "")))
