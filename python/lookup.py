"""Find one icon for a domain.

A URI record at `_icon.<domain>` wins: its HTTPS targets are tried in priority order and the
site is not scraped. Otherwise the homepage is read until `</head>` for icon links,
`<meta itemprop="image">`, and a web app manifest. `/apple-touch-icon.png` and
`/favicon.ico` are tried as well, on the host the page landed on. A homepage that reaches
the download cap is still parsed from the bytes that arrived.

`www.example.com` and `example.com` are the same host, either way. A redirect between them
is an ordinary same-host redirect: the page's icons are used at once.

A redirect to any other host is one fallback. That host is searched only when this host
produced no icon, so a small icon here is kept. The homepage fetch does not follow a second
cross-host redirect. Within one host, the largest image Pillow accepts is kept.
A timeout with no image is temporary and does not use a carried icon. A definite
miss uses a carried icon when the image has one for that name. `www` and the
bare name share a carried icon. That result is an ordinary icon.
"""

import os
from dataclasses import dataclass
from enum import Enum

from carried import carried_png
from dnsuri import ApiKind, query_icon_uri
from fetch import FetchKind, FetchResult, callable_accepts, fetch_http, fetch_site, hostname_of, same_site
from images import to_png128
from manifest import manifest_icons
from page import page_refs

MAX_PAGE_ICONS = 8
MAX_META_IMAGES = 4
MAX_MANIFESTS = 2
MAX_MANIFEST_ICONS = 8
DEFAULT_API = "https://api.isthisyou.org/"


class ResultKind(Enum):
    ICON = "icon"
    MISS = "miss"
    TEMPORARY = "temporary"


@dataclass(frozen=True)
class LookupResult:
    kind: ResultKind
    png: bytes = b""


def _call(fetch, url, *, cross_host=None, head_only=False):
    try:
        kwargs = {}
        if cross_host is not None and callable_accepts(fetch, "cross_host"):
            kwargs["cross_host"] = cross_host
        if head_only and callable_accepts(fetch, "head_only"):
            kwargs["head_only"] = True
        if kwargs:
            return fetch(url, **kwargs)
        return fetch(url)
    except (OSError, UnicodeError, ValueError, TypeError):
        return FetchResult(FetchKind.TEMPORARY, final_url=url)


def _take(urls: list[str], limit: int) -> list[str]:
    chosen: list[str] = []
    for url in urls:
        if url in chosen:
            continue
        chosen.append(url)
        if len(chosen) >= limit:
            break
    return chosen


def _root(host: str) -> str:
    if ":" in host:
        return "https://[" + host + "]"
    return "https://" + host


def _candidates(hosts: list[str], hrefs: list[str]) -> list[str]:
    chosen: list[str] = []
    for href in hrefs:
        if href not in chosen:
            chosen.append(href)
    for host in hosts:
        root = _root(host)
        for path in ("/apple-touch-icon.png", "/favicon.ico"):
            extra = root + path
            if extra not in chosen:
                chosen.append(extra)
    return chosen


def _from_uris(urls: tuple[str, ...], fetch) -> LookupResult:
    saw_temporary = False
    for url in urls:
        got = _call(fetch, url)
        if got.kind == FetchKind.OK:
            icon = to_png128(got.body)
            if icon is not None:
                return LookupResult(ResultKind.ICON, icon.png)
            continue
        if got.kind == FetchKind.TEMPORARY:
            saw_temporary = True
    if saw_temporary:
        return LookupResult(ResultKind.TEMPORARY)
    return LookupResult(ResultKind.MISS)


def _discovered(fetch, refs, saw_temporary: bool) -> tuple[list[str], bool]:
    icons: list[str] = []
    for manifest_url in _take(refs.manifests, MAX_MANIFESTS):
        got = _call(fetch, manifest_url)
        if got.kind == FetchKind.TEMPORARY:
            saw_temporary = True
            continue
        if got.kind != FetchKind.OK:
            continue
        icons.extend(manifest_icons(got.body, got.final_url or manifest_url))
    discovered: list[str] = []
    parts = _take(refs.links, MAX_PAGE_ICONS) + _take(refs.images, MAX_META_IMAGES) + _take(icons, MAX_MANIFEST_ICONS)
    for url in parts:
        if url not in discovered:
            discovered.append(url)
    return discovered, saw_temporary


def _images(fetch, urls: list[str], saw_temporary: bool) -> tuple[list[tuple[bytes, int, str]], bool]:
    """Real icons from `urls`, as `(png, source area, final host)`."""
    found: list[tuple[bytes, int, str]] = []
    for url in urls:
        got = _call(fetch, url)
        if got.kind == FetchKind.TEMPORARY:
            saw_temporary = True
            continue
        if got.kind != FetchKind.OK:
            continue
        icon = to_png128(got.body)
        if icon is None:
            continue
        found.append((icon.png, icon.area, hostname_of(got.final_url or url)))
    return found, saw_temporary


def _largest(images: list[tuple[bytes, int, str]]) -> bytes:
    best_area = -1
    best = b""
    for png, area, _host in images:
        if area <= best_area:
            continue
        best_area = area
        best = png
    return best


def _page_icons(fetch, page, host: str, saw_temporary: bool) -> tuple[list[str], bool]:
    """Icons declared by `page` when its final host is `host` (or its `www` name)."""
    final = page.final_url
    if page.kind != FetchKind.OK or not host or not same_site(hostname_of(final), host):
        return [], saw_temporary
    return _discovered(fetch, page_refs(page.body, final), saw_temporary)


def _fallback_host(name: str, page) -> str:
    """The one other host a homepage redirect may fall back to.

    `www` and the bare name are not another host.
    """
    requested = name.lower()
    first = hostname_of(page.first_redirect) if page.first_redirect else ""
    if first and not same_site(first, requested):
        return first
    hop = page.redirect_host
    if hop and not same_site(hop, requested):
        return hop
    return ""


def _site_hosts(name: str, page) -> list[str]:
    """The requested name, plus the host the page landed on when that is its `www` name."""
    hosts = [name.lower()]
    if page.kind != FetchKind.OK or not page.final_url:
        return hosts
    final = hostname_of(page.final_url)
    if final and final not in hosts and same_site(final, name):
        hosts.append(final)
    return hosts


def _from_site(name: str, fetch, saw_temporary: bool) -> LookupResult:
    page_url = "https://" + name + "/"
    page = _call(fetch, page_url, cross_host="once", head_only=True)
    if page.kind == FetchKind.TEMPORARY:
        saw_temporary = True
    discovered, saw_temporary = _page_icons(fetch, page, name.lower(), saw_temporary)
    images, saw_temporary = _images(fetch, _candidates(_site_hosts(name, page), discovered), saw_temporary)
    if images:
        return LookupResult(ResultKind.ICON, _largest(images))
    fallback = _fallback_host(name, page)
    if fallback:
        discovered, saw_temporary = _page_icons(fetch, page, fallback, saw_temporary)
        extra, saw_temporary = _images(fetch, _candidates([fallback], discovered), saw_temporary)
        best = _largest(extra)
        if best:
            return LookupResult(ResultKind.ICON, best)
    if saw_temporary:
        return LookupResult(ResultKind.TEMPORARY)
    return LookupResult(ResultKind.MISS)


def _live_api(name: str) -> tuple[ApiKind, tuple[str, ...]]:
    base = os.environ.get("JSON_DNS_API", DEFAULT_API)
    return query_icon_uri(name, base, fetch_http)


def lookup_icon(name: str, fetch=None, api=None) -> LookupResult:
    fetch = fetch if fetch is not None else fetch_site
    api = api if api is not None else _live_api
    try:
        api_kind, urls = api(name)
    except (OSError, UnicodeError, ValueError, TypeError):
        api_kind, urls = ApiKind.TEMPORARY, ()
    if api_kind == ApiKind.FOUND and urls:
        result = _from_uris(urls, fetch)
    else:
        result = _from_site(name, fetch, saw_temporary=api_kind == ApiKind.TEMPORARY)
    if result.kind == ResultKind.MISS:
        png = carried_png(name)
        if png:
            return LookupResult(ResultKind.ICON, png)
    return result
