"""Lookup order: a URI target wins, otherwise the largest site icon, else miss or temporary."""

import io

from dnsuri import ApiKind
from fetch import FetchKind, FetchResult
from lookup import ResultKind, lookup_icon
from page import icon_links
from PIL import Image


def _png(width, height, color):
    image = Image.new("RGBA", (width, height), color)
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


RED = _png(16, 16, (255, 0, 0, 255))
GREEN = _png(64, 64, (0, 255, 0, 255))


def _ok(body, url="https://example.com/"):
    return FetchResult(FetchKind.OK, body=body, final_url=url, status=200)


def test_icon_links_skip_svg_and_follow_base():
    html = """
    <base href="https://cdn.example/static/">
    <link rel="shortcut icon" href="favicon.ico">
    <link rel="apple-touch-icon" href="/touch.png">
    <link rel="icon" type="image/svg+xml" href="mark.svg">
    <link rel="icon" href="http://cdn.example/plain.png">
    <link rel="mask-icon" href="mask.svg">
    """
    assert icon_links(html.encode(), "https://example.com/") == [
        "https://cdn.example/static/favicon.ico",
        "https://cdn.example/touch.png",
    ]


def test_uri_wins_and_the_site_is_not_fetched():
    calls = []

    def fetch(url):
        calls.append(url)
        assert url == "https://cdn.example/a.png"
        return _ok(RED, url)

    def api(_name):
        return ApiKind.FOUND, ("https://cdn.example/a.png", )

    result = lookup_icon("example.com", fetch=fetch, api=api)
    assert result.kind == ResultKind.ICON
    assert calls == ["https://cdn.example/a.png"]


def test_failed_uri_does_not_fall_through_to_the_site():
    calls = []

    def fetch(url):
        calls.append(url)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    def api(_name):
        return ApiKind.FOUND, ("https://cdn.example/missing.png", )

    result = lookup_icon("example.com", fetch=fetch, api=api)
    assert result.kind == ResultKind.MISS
    assert calls == ["https://cdn.example/missing.png"]


def test_uri_timeout_is_temporary():

    def fetch(url):
        return FetchResult(FetchKind.TEMPORARY, final_url=url)

    def api(_name):
        return ApiKind.FOUND, ("https://cdn.example/a.png", )

    assert lookup_icon("example.com", fetch=fetch, api=api).kind == ResultKind.TEMPORARY


def test_next_uri_is_used_when_the_first_is_not_an_image():
    calls = []

    def fetch(url):
        calls.append(url)
        if url.endswith("first.png"):
            return _ok(b"<html>not an icon</html>", url)
        return _ok(GREEN, url)

    def api(_name):
        return ApiKind.FOUND, ("https://cdn.example/first.png", "https://cdn.example/second.png")

    result = lookup_icon("example.com", fetch=fetch, api=api)
    assert result.kind == ResultKind.ICON
    assert calls == ["https://cdn.example/first.png", "https://cdn.example/second.png"]


def test_largest_site_icon_wins():
    page = b'<link rel="icon" href="/small.png"><link rel="apple-touch-icon" href="/large.png">'

    def fetch(url):
        if url == "https://example.com/":
            return _ok(page, url)
        if url.endswith("/small.png"):
            return _ok(RED, url)
        if url.endswith("/large.png"):
            return _ok(GREEN, url)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("example.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    assert result.kind == ResultKind.ICON
    image = Image.open(io.BytesIO(result.png))
    box = image.getchannel("A").getbbox()
    assert (box[2] - box[0], box[3] - box[1]) == (64, 64)


def test_blocked_page_is_not_parsed():
    calls = []
    html = b"<html><link rel='icon' href='https://cdn.example/hidden.png'></html>"

    def fetch(url):
        calls.append(url)
        if url == "https://example.com/":
            return FetchResult(FetchKind.BLOCKED, body=html, final_url=url, status=403)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("example.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    assert result.kind == ResultKind.MISS
    assert "https://cdn.example/hidden.png" not in calls
    assert "https://example.com/favicon.ico" in calls
    assert "https://example.com/apple-touch-icon.png" in calls


def test_timeout_with_no_icon_is_temporary():

    def fetch(url):
        if url == "https://example.com/":
            return FetchResult(FetchKind.TEMPORARY, final_url=url)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("example.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    assert result.kind == ResultKind.TEMPORARY


def test_api_timeout_still_uses_a_site_icon():

    def fetch(url):
        if url == "https://example.com/favicon.ico":
            return _ok(RED, url)
        if url == "https://example.com/":
            return FetchResult(FetchKind.ABSENT, final_url=url, status=404)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("example.com", fetch=fetch, api=lambda _name: (ApiKind.TEMPORARY, ()))
    assert result.kind == ResultKind.ICON


def test_api_timeout_and_site_miss_is_temporary():

    def fetch(url):
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("example.com", fetch=fetch, api=lambda _name: (ApiKind.TEMPORARY, ()))
    assert result.kind == ResultKind.TEMPORARY


def test_definite_miss_when_nothing_exists():

    def fetch(url):
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("example.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    assert result.kind == ResultKind.MISS
