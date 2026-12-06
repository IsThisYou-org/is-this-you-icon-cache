"""Find one icon for a domain.

A URI record at `_icon.<domain>` wins: its HTTPS targets are tried in priority order and the
site is not scraped. Otherwise the homepage is read for icon links, then
`/apple-touch-icon.png` and `/favicon.ico`. The largest image Pillow accepts is kept.
A timeout with no image is temporary. A definite miss from every step is a miss.
"""

import os
from dataclasses import dataclass
from enum import Enum

from dnsuri import ApiKind, query_icon_uri
from fetch import FetchKind, FetchResult, fetch_http, fetch_site
from images import to_png128
from page import icon_links

MAX_PAGE_ICONS = 8
DEFAULT_API = "https://api.isthisyou.org/"


class ResultKind(Enum):
    ICON = "icon"
    MISS = "miss"
    TEMPORARY = "temporary"


@dataclass(frozen=True)
class LookupResult:
    kind: ResultKind
    png: bytes = b""


def _call(fetch, url):
    try:
        return fetch(url)
    except (OSError, UnicodeError, ValueError, TypeError):
        return FetchResult(FetchKind.TEMPORARY, final_url=url)


def _candidates(name: str, hrefs: list[str]) -> list[str]:
    chosen: list[str] = []
    for href in hrefs:
        if href in chosen:
            continue
        chosen.append(href)
        if len(chosen) >= MAX_PAGE_ICONS:
            break
    for extra in ("https://" + name + "/apple-touch-icon.png", "https://" + name + "/favicon.ico"):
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


def _from_site(name: str, fetch, saw_temporary: bool) -> LookupResult:
    page_url = "https://" + name + "/"
    page = _call(fetch, page_url)
    hrefs: list[str] = []
    if page.kind == FetchKind.OK:
        hrefs = icon_links(page.body, page.final_url or page_url)
    elif page.kind == FetchKind.TEMPORARY:
        saw_temporary = True
    best_area = -1
    best = b""
    for url in _candidates(name, hrefs):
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
