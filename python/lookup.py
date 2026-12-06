"""Resolve one normalised domain to a PNG, or to a definite miss."""

import time

from cachestore import store_hit, store_miss
from dnsapi import lookup_uri_urls
from errors import TemporaryFailure
from httpfetch import Blocked, NotFound, Unusable, fetch
from images import open_icon, render_128
from page import icon_links

LOOKUP_BUDGET_S = 20.0
_DATA_ROOT = "/opt/data"


def lookup_domain(name: str, data_root: str = _DATA_ROOT) -> bytes | None:
    """Return PNG bytes, or None when every step was a definite miss.

    Raises TemporaryFailure when a timeout or network error means the result
    must not be cached. A URI record that yields an HTTPS URL wins outright:
    the site is not consulted.
    """
    deadline = time.monotonic() + LOOKUP_BUDGET_S
    urls = lookup_uri_urls(name)
    if urls:
        return _first_icon(name, urls, deadline, data_root)
    candidates, saw_temporary = _site_candidates(name, deadline)
    return _largest_icon(name, candidates, deadline, data_root, saw_temporary)


def _site_candidates(name: str, deadline: float) -> tuple[list[str], bool]:
    page = f"https://{name}/"
    saw_temporary = False
    links: list[str] = []
    try:
        _status, _headers, body, final = fetch(page, deadline)
    except TemporaryFailure:
        saw_temporary = True
    except (NotFound, Blocked, Unusable):
        pass
    else:
        links = icon_links(body.decode("utf-8", "replace"), final)
    well_known = [
        f"https://{name}/apple-touch-icon.png",
        f"https://{name}/favicon.ico",
    ]
    return _dedupe(links + well_known), saw_temporary


def _first_icon(name: str, urls: list[str], deadline: float, data_root: str) -> bytes | None:
    saw_temporary = False
    for url in urls:
        try:
            image = _fetch_image(url, deadline)
        except TemporaryFailure:
            saw_temporary = True
            continue
        png = None if image is None else render_128(image)
        if image is not None:
            image.close()
        if png:
            store_hit(data_root, name, png)
            return png
    if saw_temporary:
        raise TemporaryFailure("uri")
    store_miss(data_root, name)
    return None


def _largest_icon(name: str, urls: list[str], deadline: float, data_root: str, saw_temporary: bool) -> bytes | None:
    best = None
    best_area = -1
    for url in urls:
        try:
            image = _fetch_image(url, deadline)
        except TemporaryFailure:
            saw_temporary = True
            continue
        if image is None:
            continue
        area = image.size[0] * image.size[1]
        if area > best_area:
            if best is not None:
                best.close()
            best = image
            best_area = area
        else:
            image.close()
    png = None if best is None else render_128(best)
    if best is not None:
        best.close()
    if png:
        store_hit(data_root, name, png)
        return png
    if saw_temporary:
        raise TemporaryFailure("fetch")
    store_miss(data_root, name)
    return None


def _fetch_image(url: str, deadline: float):
    try:
        _status, _headers, body, _final = fetch(url, deadline)
    except (NotFound, Blocked, Unusable):
        return None
    return open_icon(body)


def _dedupe(urls: list[str]) -> list[str]:
    seen = set()
    ordered = []
    for url in urls:
        if url in seen:
            continue
        seen.add(url)
        ordered.append(url)
    return ordered
