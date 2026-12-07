"""Collect icon URLs from a fetched HTML page."""

import urllib.parse
from html.parser import HTMLParser

_ICON_RELS = {"icon", "apple-touch-icon", "apple-touch-icon-precomposed"}


def _https_url(base: str, href: str) -> str | None:
    text = href.strip()
    if not text or text.lower().startswith("data:"):
        return None
    if text.startswith("//"):
        text = "https:" + text
    joined = urllib.parse.urljoin(base, text)
    parts = urllib.parse.urlsplit(joined)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        return None
    path = parts.path or "/"
    if path.lower().endswith((".svg", ".svgz")):
        return None
    return urllib.parse.urlunsplit(("https", parts.netloc, path, parts.query, ""))


class _IconParser(HTMLParser):

    def __init__(self, page_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.page_url = page_url
        self.base = page_url
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        attr = {}
        for key, value in attrs:
            if key:
                attr[key.lower()] = value or ""
        if tag == "base":
            href = attr.get("href", "").strip()
            if href:
                joined = urllib.parse.urljoin(self.page_url, href)
                parts = urllib.parse.urlsplit(joined)
                if parts.scheme == "https" and parts.hostname:
                    self.base = urllib.parse.urlunsplit(("https", parts.netloc, parts.path or "/", parts.query, ""))
            return
        if tag != "link":
            return
        rels = set(attr.get("rel", "").lower().split())
        if rels.isdisjoint(_ICON_RELS):
            return
        if "svg" in attr.get("type", "").lower():
            return
        url = _https_url(self.base, attr.get("href", ""))
        if url is not None:
            self.hrefs.append(url)


def icon_links(html: bytes, page_url: str) -> list[str]:
    """HTTPS icon URLs referenced by link tags, in document order, without duplicates."""
    parser = _IconParser(page_url)
    parser.feed(html.decode("utf-8", errors="replace"))
    parser.close()
    found: list[str] = []
    for href in parser.hrefs:
        if href not in found:
            found.append(href)
    return found
