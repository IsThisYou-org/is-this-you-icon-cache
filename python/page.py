"""Collect icon URLs from a fetched HTML page."""

import urllib.parse
from dataclasses import dataclass
from html.parser import HTMLParser

_ICON_RELS = {"icon", "apple-touch-icon", "apple-touch-icon-precomposed"}


def https_icon_url(base: str, href: str) -> str | None:
    """Resolve `href` against `base` and keep an HTTPS URL that can be an icon.

    `data:` URLs, credentials, and SVG targets are rejected. A protocol-relative
    URL is read as HTTPS.
    """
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


def _unique(urls: list[str]) -> list[str]:
    found: list[str] = []
    for url in urls:
        if url not in found:
            found.append(url)
    return found


@dataclass(frozen=True)
class PageRefs:
    """Icon URLs from one page, in document order, without duplicates."""

    links: list[str]
    images: list[str]
    manifests: list[str]


class _IconParser(HTMLParser):

    def __init__(self, page_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.page_url = page_url
        self.base = page_url
        self.links: list[str] = []
        self.images: list[str] = []
        self.manifests: list[str] = []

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
        if tag == "meta":
            props = set(attr.get("itemprop", "").lower().split())
            if "image" not in props:
                return
            url = https_icon_url(self.base, attr.get("content", ""))
            if url is not None:
                self.images.append(url)
            return
        if tag != "link":
            return
        rels = set(attr.get("rel", "").lower().split())
        if "manifest" in rels:
            url = https_icon_url(self.base, attr.get("href", ""))
            if url is not None:
                self.manifests.append(url)
        if rels.isdisjoint(_ICON_RELS):
            return
        if "svg" in attr.get("type", "").lower():
            return
        url = https_icon_url(self.base, attr.get("href", ""))
        if url is not None:
            self.links.append(url)


def page_refs(html: bytes, page_url: str) -> PageRefs:
    """Icon links, `itemprop=image` URLs, and manifest URLs from one HTML page."""
    parser = _IconParser(page_url)
    parser.feed(html.decode("utf-8", errors="replace"))
    parser.close()
    return PageRefs(_unique(parser.links), _unique(parser.images), _unique(parser.manifests))


def icon_links(html: bytes, page_url: str) -> list[str]:
    """HTTPS icon URLs referenced by link tags, in document order, without duplicates."""
    return page_refs(html, page_url).links
