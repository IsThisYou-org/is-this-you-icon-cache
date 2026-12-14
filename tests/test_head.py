"""Homepage HTML stops at </head>. Hitting the size cap does not discard that prefix."""

import io
import socket

import pytest
from dnsuri import ApiKind
from fetch import MAX_BYTES, FetchKind, FetchResult, fetch_site, read_html_head
from lookup import ResultKind, lookup_icon
from PIL import Image


def _png(width, height, color):
    image = Image.new("RGBA", (width, height), color)
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


RED = _png(16, 16, (255, 0, 0, 255))
GREEN = _png(64, 64, (0, 128, 0, 255))


def _resolver(host):

    def resolver(name):
        assert name == host
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1", 443))]

    return resolver


def test_reading_stops_once_head_has_closed():
    page = b"<html><HEAD><link rel='icon' href='/a.png'></head><body>" + (b"Z" * 100000)
    consumed = {"n": 0, "reads": 0}

    def read(n):
        consumed["reads"] += 1
        start = consumed["n"]
        piece = page[start:start + min(30, n)]
        consumed["n"] = start + len(piece)
        return piece

    got = read_html_head(read)
    end = page.lower().find(b"</head>") + len(b"</head>")
    assert got.lower().endswith(b"</head>")
    assert b"ZZ" not in got
    assert b"/a.png" in got
    assert consumed["n"] <= end + 30
    assert consumed["reads"] < 20


def test_head_split_across_reads_is_still_the_end():
    parts = [b"<head><link rel=icon href='/a.png'></he", b"ad><body>" + (b"Q" * 1000)]
    pending = {"i": 0}

    def read(_n):
        index = pending["i"]
        pending["i"] += 1
        if index >= len(parts):
            return b""
        return parts[index]

    got = read_html_head(read)
    assert got == b"<head><link rel=icon href='/a.png'></head>"
    assert pending["i"] == 2


def test_oversized_homepage_head_is_parsed_and_icons_over_the_cap_are_not():
    link = b'<link rel="apple-touch-icon" href="https://cdn.example/logo.png">'
    html = b"<!DOCTYPE html><html><head>" + link + b"</head><body>" + (b"y" * (MAX_BYTES + 200))
    assert len(html) > MAX_BYTES

    def transport(hostname, ip, port, target, timeout, head_only=False):
        return 200, (("content-type", "text/html"), ), html

    kept = fetch_site(
        "https://example.com/",
        resolver=_resolver("example.com"),
        transport=transport,
        cross_host="once",
        head_only=True,
    )
    assert kept.kind == FetchKind.OK
    assert len(kept.body) <= MAX_BYTES
    assert b"logo.png" in kept.body

    rejected = fetch_site(
        "https://example.com/logo.png",
        resolver=_resolver("example.com"),
        transport=transport,
        head_only=False,
    )
    assert rejected.kind == FetchKind.ABSENT, "an image over the cap must be rejected"

    manifest = fetch_site(
        "https://example.com/manifest.webmanifest",
        resolver=_resolver("example.com"),
        transport=transport,
    )
    assert manifest.kind == FetchKind.ABSENT, "a manifest over the cap must be rejected"

    def fetch(url, cross_host="follow", head_only=False):
        if url == "https://cdn.example/logo.png":
            return FetchResult(FetchKind.OK, body=GREEN, final_url=url, status=200)
        if url.endswith("/favicon.ico"):
            return FetchResult(FetchKind.OK, body=RED, final_url=url, status=200)
        return fetch_site(
            url,
            resolver=_resolver("example.com"),
            transport=transport,
            cross_host=cross_host,
            head_only=head_only,
        )

    result = lookup_icon("example.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    assert result.kind == ResultKind.ICON
    image = Image.open(io.BytesIO(result.png))
    assert image.getpixel((64, 64))[:3] == (0, 128, 0)


def test_limit_and_head_only_name_the_field():
    with pytest.raises(ValueError, match="limit"):
        read_html_head(lambda _n: b"", limit=0)
    with pytest.raises(TypeError, match="head_only"):
        fetch_site("https://example.com/", head_only="yes")
    with pytest.raises(TypeError, match="read"):

        def bad(_n):
            return "text"

        read_html_head(bad)
