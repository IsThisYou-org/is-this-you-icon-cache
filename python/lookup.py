"""Find one icon for a domain.

A URI record at `_icon.<domain>` wins: its HTTPS targets are tried in priority order and the
site is not scraped. Otherwise the homepage is read for icon links, `<meta itemprop="image">`,
and a web app manifest. `/apple-touch-icon.png` and `/favicon.ico` are tried as well.

When the homepage's first response redirects to a different host, that host is searched the
same way. The homepage fetch follows at most one cross-host redirect and does not repeat the
search on a further host. The largest image Pillow accepts is kept. A timeout with no image
is temporary. A definite miss from every step is a miss.
"""

import inspect
import os
from dataclasses import dataclass
from enum import Enum

from dnsuri import ApiKind, query_icon_uri
from fetch import FetchKind, FetchResult, fetch_http, fetch_site, hostname_of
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


def _accepts_cross_host(fetch) -> bool:
    try:
        params = inspect.signature(fetch).parameters
    except (TypeError, ValueError):
        return False
    if "cross_host" in params:
        return True
    return any(item.kind == inspect.Parameter.VAR_KEYWORD for item in params.values())


def _call(fetch, url, *, cross_host=None):
    try:
        if cross_host is not None and _accepts_cross_host(fetch):
            return fetch(url, cross_host=cross_host)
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


def _from_site(name: str, fetch, saw_temporary: bool) -> LookupResult:
    page_url = "https://" + name + "/"
    page = _call(fetch, page_url, cross_host="once")
    if page.kind == FetchKind.TEMPORARY:
        saw_temporary = True
    first_host = hostname_of(page.first_redirect) if page.first_redirect else ""
    extra = first_host if first_host and first_host != name.lower() else ""
    final = page.final_url or page_url
    final_host = hostname_of(final)
    discovered: list[str] = []
    on_requested = final_host == name.lower()
    on_hop = bool(page.redirect_host) and final_host == page.redirect_host
    if page.kind == FetchKind.OK and (on_requested or on_hop):
        discovered, saw_temporary = _discovered(fetch, page_refs(page.body, final), saw_temporary)
    hosts = [name, extra] if extra else [name]
    best_area = -1
    best = b""
    for url in _candidates(hosts, discovered):
        got = _call(fetch, url)
        if got.kind == FetchKind.TEMPORARY:
            saw_temporary = True
            continue
        if got.kind != FetchKind.OK:
            continue
        icon = to_png128(got.body)
        if icon is None or icon.area <= best_area:
            continue
        best_area = icon.area
        best = icon.png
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
        return _from_uris(urls, fetch)
    return _from_site(name, fetch, saw_temporary=api_kind == ApiKind.TEMPORARY)
