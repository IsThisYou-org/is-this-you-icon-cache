"""Lookup order: a URI target wins, otherwise the largest site icon, else a carried icon or a miss."""

import io
import json

import carried
from dnsuri import ApiKind
from fetch import FetchKind, FetchResult
from lookup import ResultKind, lookup_icon
from page import icon_links, page_refs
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
    assert (box[2] - box[0], box[3] - box[1]) == (128, 128)
    assert image.getpixel((64, 64))[:3] == (0, 255, 0)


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


def test_itemprop_image_and_manifest_join_link_icons():
    html = """
    <base href="https://cdn.example/app/">
    <link rel="manifest" href="app.webmanifest">
    <meta itemprop="name image" content="logo.png">
    <meta itemprop="image" content="logo.svg">
    <meta itemprop="image" content="http://cdn.example/plain.png">
    """
    refs = page_refs(html.encode(), "https://example.com/")
    assert refs.images == ["https://cdn.example/app/logo.png"]
    assert refs.manifests == ["https://cdn.example/app/app.webmanifest"]


def test_meta_image_can_beat_a_smaller_link_icon():
    page = b'<link rel="icon" href="/small.png"><meta itemprop="image" content="/brand.png">'

    def fetch(url):
        if url == "https://example.com/":
            return _ok(page, url)
        if url.endswith("/small.png"):
            return _ok(RED, url)
        if url.endswith("/brand.png"):
            return _ok(GREEN, url)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("example.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    image = Image.open(io.BytesIO(result.png))
    assert image.getpixel((64, 64))[:3] == (0, 255, 0)


def test_manifest_icons_are_fetched_with_the_same_fetch_and_largest_wins():
    page = b'<link rel="manifest" href="/manifest.webmanifest">'
    manifest = json.dumps({
        "icons": [
            {
                "src": "small.png",
                "sizes": "16x16",
                "type": "image/png"
            },
            {
                "src": "large.png",
                "sizes": "64x64",
                "type": "image/png"
            },
            {
                "src": "mark.svg",
                "sizes": "any",
                "type": "image/svg+xml"
            },
        ]
    }).encode()
    calls = []

    def fetch(url):
        calls.append(url)
        if url == "https://example.com/":
            return _ok(page, url)
        if url.endswith("/manifest.webmanifest"):
            return _ok(manifest, "https://cdn.example/manifest.webmanifest")
        if url == "https://cdn.example/large.png":
            return _ok(GREEN, url)
        if url == "https://cdn.example/small.png":
            return _ok(RED, url)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("example.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    assert "https://cdn.example/mark.svg" not in calls
    assert "https://cdn.example/large.png" in calls
    image = Image.open(io.BytesIO(result.png))
    assert image.getpixel((64, 64))[:3] == (0, 255, 0)


def test_blocked_manifest_is_not_parsed():
    page = b'<link rel="manifest" href="https://example.com/manifest.webmanifest">'
    calls = []

    def fetch(url):
        calls.append(url)
        if url == "https://example.com/":
            return _ok(page, url)
        if url.endswith("manifest.webmanifest"):
            body = b'{"icons":[{"src":"https://cdn.example/hidden.png","sizes":"128x128"}]}'
            return FetchResult(FetchKind.BLOCKED, body=body, final_url=url, status=403)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("example.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    assert result.kind == ResultKind.MISS
    assert "https://cdn.example/hidden.png" not in calls


def test_meta_image_is_kept_when_link_icons_fill_the_cap():
    links = "".join(f'<link rel="icon" href="/l{i}.png">' for i in range(8))
    page = (links + '<meta itemprop="image" content="/brand.png">').encode()
    calls = []

    def fetch(url):
        calls.append(url)
        if url == "https://example.com/":
            return _ok(page, url)
        if url.endswith("/brand.png"):
            return _ok(GREEN, url)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("example.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    assert "https://example.com/brand.png" in calls
    image = Image.open(io.BytesIO(result.png))
    assert image.getpixel((64, 64))[:3] == (0, 255, 0)


def test_small_original_icon_is_kept_instead_of_a_larger_redirect_host_icon():
    """drive.google.com keeps its own favicon; the accounts.google.com login icon does not replace it."""
    page = FetchResult(
        FetchKind.OK,
        body=b'<link rel="icon" href="/huge.png"><meta itemprop="image" content="/bigger.png">',
        final_url="https://accounts.google.com/ServiceLogin",
        status=200,
        first_redirect="https://accounts.google.com/ServiceLogin",
        redirect_host="accounts.google.com",
    )
    calls = []

    def fetch(url):
        calls.append(url)
        if url == "https://drive.google.com/":
            return page
        if url == "https://drive.google.com/favicon.ico":
            return _ok(RED, url)
        if "accounts.google.com" in url:
            return _ok(GREEN, url)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("drive.google.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    image = Image.open(io.BytesIO(result.png))
    assert image.getpixel((64, 64))[:3] == (255, 0, 0)
    assert "https://drive.google.com/favicon.ico" in calls
    assert "https://accounts.google.com/huge.png" not in calls
    assert "https://accounts.google.com/favicon.ico" not in calls


def test_apex_redirect_to_www_uses_the_larger_page_icon():
    """wechat.com sends the browser to www, but the 16px favicon must not hide the page's icon."""
    page = FetchResult(
        FetchKind.OK,
        body=b'<link rel="apple-touch-icon-precomposed" href="https://cdn.example/touch-180.png">',
        final_url="https://www.wechat.com/en",
        status=200,
        first_redirect="https://www.wechat.com/en",
    )

    def fetch(url):
        if url == "https://wechat.com/":
            return page
        if url in ("https://wechat.com/favicon.ico", "https://www.wechat.com/favicon.ico"):
            return FetchResult(FetchKind.OK, body=RED, final_url="https://www.wechat.com/favicon.ico", status=200)
        if url == "https://cdn.example/touch-180.png":
            return _ok(GREEN, url)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("wechat.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    image = Image.open(io.BytesIO(result.png))
    assert image.getpixel((64, 64))[:3] == (0, 255, 0)


def test_www_redirect_to_apex_uses_the_larger_page_icon():
    page = FetchResult(
        FetchKind.OK,
        body=b'<link rel="apple-touch-icon" href="https://cdn.example/touch-180.png">',
        final_url="https://wechat.com/",
        status=200,
        first_redirect="https://wechat.com/",
    )

    def fetch(url):
        if url == "https://www.wechat.com/":
            return page
        if url in ("https://www.wechat.com/favicon.ico", "https://wechat.com/favicon.ico"):
            return FetchResult(FetchKind.OK, body=RED, final_url="https://wechat.com/favicon.ico", status=200)
        if url == "https://cdn.example/touch-180.png":
            return _ok(GREEN, url)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("www.wechat.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    image = Image.open(io.BytesIO(result.png))
    assert image.getpixel((64, 64))[:3] == (0, 255, 0)


def test_favicon_that_lands_on_the_fallback_host_does_not_hide_its_larger_icon():
    """pinterest.com/favicon.ico redirects to www, whose page names a larger icon."""
    page = FetchResult(
        FetchKind.OK,
        body=b'<head><link rel="apple-touch-icon" href="https://s.example/logo.png"></head>',
        final_url="https://www.example.com/",
        status=200,
        first_redirect="https://www.example.com/",
        redirect_host="www.example.com",
    )
    calls = []

    def fetch(url):
        calls.append(url)
        if url == "https://example.com/":
            return page
        if url == "https://example.com/favicon.ico":
            return FetchResult(FetchKind.OK, body=RED, final_url="https://www.example.com/favicon.ico", status=200)
        if url == "https://s.example/logo.png":
            return _ok(GREEN, url)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("example.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    image = Image.open(io.BytesIO(result.png))
    assert image.getpixel((64, 64))[:3] == (0, 255, 0)
    assert "https://s.example/logo.png" in calls


def test_cdn_icon_on_the_original_host_is_not_replaced_by_the_fallback_page():
    """drive.google.com's favicon is on a CDN, not on the login host, so the login icon is ignored."""
    page = FetchResult(
        FetchKind.OK,
        body=b'<link rel="icon" href="https://accounts.example/huge.png">',
        final_url="https://accounts.example/ServiceLogin",
        status=200,
        first_redirect="https://accounts.example/ServiceLogin",
        redirect_host="accounts.example",
    )
    calls = []

    def fetch(url):
        calls.append(url)
        if url == "https://drive.example/":
            return page
        if url == "https://drive.example/favicon.ico":
            return FetchResult(FetchKind.OK, body=RED, final_url="https://cdn.example/drive.ico", status=200)
        if "accounts.example" in url:
            return _ok(GREEN, url)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("drive.example", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    image = Image.open(io.BytesIO(result.png))
    assert image.getpixel((64, 64))[:3] == (255, 0, 0)
    assert "https://accounts.example/huge.png" not in calls


def test_redirect_host_is_used_only_when_the_original_host_has_no_icon():
    """gmail.com has no icon of its own, so the mail.google.com favicon is the fallback."""
    page = FetchResult(
        FetchKind.ABSENT,
        final_url="https://mail.google.com/mail/u/0/",
        status=301,
        first_redirect="https://mail.google.com/mail/u/0/",
        redirect_host="mail.google.com",
    )
    calls = []

    def fetch(url):
        calls.append(url)
        if url == "https://gmail.com/":
            return page
        if url == "https://mail.google.com/favicon.ico":
            return _ok(GREEN, url)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("gmail.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    assert result.kind == ResultKind.ICON
    image = Image.open(io.BytesIO(result.png))
    assert image.getpixel((64, 64))[:3] == (0, 255, 0)
    assert calls.index("https://gmail.com/favicon.ico") < calls.index("https://mail.google.com/favicon.ico")
    assert "https://accounts.google.com/favicon.ico" not in calls


def test_fallback_host_uses_its_largest_icon_when_the_original_has_none():
    page = FetchResult(
        FetchKind.OK,
        body=b'<link rel="icon" href="/from-page.png">',
        final_url="https://mail.google.com/mail/u/0/",
        status=200,
        first_redirect="https://mail.google.com/mail/u/0/",
        redirect_host="mail.google.com",
    )
    calls = []

    def fetch(url):
        calls.append(url)
        if url == "https://gmail.com/":
            return page
        if url == "https://mail.google.com/from-page.png":
            return _ok(RED, url)
        if url == "https://mail.google.com/favicon.ico":
            return _ok(GREEN, url)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("gmail.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    image = Image.open(io.BytesIO(result.png))
    assert image.getpixel((64, 64))[:3] == (0, 255, 0)
    assert "https://gmail.com/favicon.ico" in calls
    assert "https://gmail.com/apple-touch-icon.png" in calls
    assert "https://mail.google.com/favicon.ico" in calls
    assert "https://mail.google.com/apple-touch-icon.png" in calls


def test_second_cross_host_is_not_searched():
    page = FetchResult(
        FetchKind.OK,
        body=b'<link rel="icon" href="https://accounts.google.com/stolen.png">',
        final_url="https://accounts.google.com/signin",
        status=200,
        first_redirect="https://mail.google.com/mail/u/0/",
        redirect_host="mail.google.com",
    )
    calls = []

    def fetch(url):
        calls.append(url)
        if url == "https://gmail.com/":
            return page
        if url == "https://mail.google.com/favicon.ico":
            return _ok(GREEN, url)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("gmail.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    assert result.kind == ResultKind.ICON
    assert "https://accounts.google.com/stolen.png" not in calls
    assert "https://accounts.google.com/favicon.ico" not in calls
    assert calls.count("https://gmail.com/") == 1


def test_cross_host_favicon_is_tried_when_the_homepage_has_no_page():
    page = FetchResult(
        FetchKind.ABSENT,
        final_url="https://mail.google.com/mail/u/0/",
        status=302,
        first_redirect="https://mail.google.com/mail/u/0/",
        redirect_host="mail.google.com",
    )
    calls = []

    def fetch(url):
        calls.append(url)
        if url == "https://gmail.com/":
            return page
        if url == "https://mail.google.com/favicon.ico":
            return _ok(GREEN, url)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("gmail.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    assert result.kind == ResultKind.ICON
    assert "https://mail.google.com/favicon.ico" in calls
    assert "https://accounts.google.com/favicon.ico" not in calls


def test_manifest_declared_size_decides_which_icons_are_fetched():
    icons = [{"src": f"/{index}.png", "sizes": f"{index}x{index}", "type": "image/png"} for index in range(1, 10)]
    page = b'<link rel="manifest" href="/m.json">'
    body = json.dumps({"icons": icons}).encode()
    calls = []

    def fetch(url):
        calls.append(url)
        if url == "https://example.com/":
            return _ok(page, url)
        if url.endswith("/m.json"):
            return _ok(body, url)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    lookup_icon("example.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    assert "https://example.com/9.png" in calls
    assert "https://example.com/2.png" in calls
    assert "https://example.com/1.png" not in calls, "sizes dropped the smallest manifest icon"


def test_homepage_fetch_allows_one_cross_host_and_icon_fetches_do_not():
    seen = []

    def fetch(url, cross_host="follow"):
        seen.append((url, cross_host))
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    lookup_icon("example.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    assert seen[0] == ("https://example.com/", "once")
    assert all(mode == "follow" for url, mode in seen[1:])
    assert "https://example.com/favicon.ico" in [url for url, _mode in seen]


def _carry(monkeypatch, tmp_path, png):
    monkeypatch.setattr(carried, "DIRECTORY", str(tmp_path))
    (tmp_path / "linkedin.com.png").write_bytes(png)


def _absent(url, cross_host="follow", head_only=False):
    return FetchResult(FetchKind.ABSENT, final_url=url, status=404)


def test_carried_icon_is_used_when_the_site_is_a_miss(monkeypatch, tmp_path):
    _carry(monkeypatch, tmp_path, RED)

    result = lookup_icon("linkedin.com", fetch=_absent, api=lambda _name: (ApiKind.NONE, ()))
    assert result.kind == ResultKind.ICON
    assert result.png == RED
    www = lookup_icon("www.linkedin.com", fetch=_absent, api=lambda _name: (ApiKind.NONE, ()))
    assert www.kind == ResultKind.ICON
    assert www.png == RED


def test_carried_icon_is_used_when_the_site_blocks(monkeypatch, tmp_path):
    _carry(monkeypatch, tmp_path, RED)

    def fetch(url, cross_host="follow", head_only=False):
        if url in ("https://linkedin.com/", "https://www.linkedin.com/"):
            return FetchResult(FetchKind.BLOCKED, final_url=url, status=403)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("www.linkedin.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    assert result.kind == ResultKind.ICON
    assert result.png == RED


def test_a_domain_without_a_carried_file_stays_a_miss(monkeypatch, tmp_path):
    _carry(monkeypatch, tmp_path, RED)
    result = lookup_icon("example.com", fetch=_absent, api=lambda _name: (ApiKind.NONE, ()))
    assert result.kind == ResultKind.MISS


def test_linkedin_without_a_carried_file_is_a_miss(monkeypatch, tmp_path):
    monkeypatch.setattr(carried, "DIRECTORY", str(tmp_path))
    result = lookup_icon("linkedin.com", fetch=_absent, api=lambda _name: (ApiKind.NONE, ()))
    assert result.kind == ResultKind.MISS


def test_fetched_icon_wins_over_a_carried_icon(monkeypatch, tmp_path):
    _carry(monkeypatch, tmp_path, RED)

    def fetch(url, cross_host="follow", head_only=False):
        if url.endswith("/favicon.ico"):
            return _ok(GREEN, url)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("linkedin.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    assert result.kind == ResultKind.ICON
    assert result.png != RED
    image = Image.open(io.BytesIO(result.png))
    assert image.getpixel((64, 64))[:3] == (0, 255, 0)


def test_uri_icon_wins_over_a_carried_icon(monkeypatch, tmp_path):
    _carry(monkeypatch, tmp_path, RED)
    calls = []

    def fetch(url, cross_host="follow", head_only=False):
        calls.append(url)
        return _ok(GREEN, url)

    result = lookup_icon("linkedin.com",
                         fetch=fetch,
                         api=lambda _name: (ApiKind.FOUND, ("https://cdn.example/a.png", )))
    assert result.kind == ResultKind.ICON
    assert calls == ["https://cdn.example/a.png"]
    image = Image.open(io.BytesIO(result.png))
    assert image.getpixel((64, 64))[:3] == (0, 255, 0)


def test_failed_uri_targets_use_a_carried_icon(monkeypatch, tmp_path):
    _carry(monkeypatch, tmp_path, RED)
    calls = []

    def fetch(url, cross_host="follow", head_only=False):
        calls.append(url)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("linkedin.com",
                         fetch=fetch,
                         api=lambda _name: (ApiKind.FOUND, ("https://cdn.example/missing.png", )))
    assert result.kind == ResultKind.ICON
    assert result.png == RED
    assert calls == ["https://cdn.example/missing.png"]


def test_temporary_failure_does_not_use_a_carried_icon(monkeypatch, tmp_path):
    _carry(monkeypatch, tmp_path, RED)

    def fetch(url, cross_host="follow", head_only=False):
        if url == "https://linkedin.com/":
            return FetchResult(FetchKind.TEMPORARY, final_url=url)
        return FetchResult(FetchKind.ABSENT, final_url=url, status=404)

    result = lookup_icon("linkedin.com", fetch=fetch, api=lambda _name: (ApiKind.NONE, ()))
    assert result.kind == ResultKind.TEMPORARY

    def uri_fetch(url, cross_host="follow", head_only=False):
        return FetchResult(FetchKind.TEMPORARY, final_url=url)

    result = lookup_icon("www.linkedin.com",
                         fetch=uri_fetch,
                         api=lambda _name: (ApiKind.FOUND, ("https://cdn.example/a.png", )))
    assert result.kind == ResultKind.TEMPORARY
