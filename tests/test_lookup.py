import io

from errors import TemporaryFailure
from httpfetch import NotFound
from lookup import lookup_domain
from PIL import Image


def _image(width, height, color):
    return Image.new("RGBA", (width, height), color)


def test_uri_hit_does_not_fetch_the_site(monkeypatch, tmp_path):
    monkeypatch.setattr("lookup.lookup_uri_urls", lambda name: ["https://cdn.example/a.png"])
    seen = []

    def fake_image(url, deadline):
        seen.append(url)
        return _image(16, 16, (9, 9, 9, 255))

    monkeypatch.setattr("lookup._fetch_image", fake_image)
    png = lookup_domain("example.com", data_root=str(tmp_path))
    assert seen == ["https://cdn.example/a.png"]
    assert png.startswith(b"\x89PNG")
    assert (tmp_path / "icons" / "example.com.png").is_file()
    assert not (tmp_path / "miss" / "example.com").exists()


def test_uri_timeout_is_not_cached_and_does_not_scrape(monkeypatch, tmp_path):

    def boom(_name):
        raise TemporaryFailure("dns-api")

    monkeypatch.setattr("lookup.lookup_uri_urls", boom)
    try:
        lookup_domain("example.com", data_root=str(tmp_path))
    except TemporaryFailure:
        pass
    else:
        raise AssertionError("expected TemporaryFailure")
    assert list(tmp_path.rglob("*")) == []


def test_definite_miss_writes_a_marker(monkeypatch, tmp_path):
    monkeypatch.setattr("lookup.lookup_uri_urls", lambda _name: [])

    def fake_fetch(url, deadline):
        raise NotFound()

    monkeypatch.setattr("lookup.fetch", fake_fetch)
    monkeypatch.setattr("lookup._fetch_image", lambda url, deadline: None)
    assert lookup_domain("example.com", data_root=str(tmp_path)) is None
    marker = tmp_path / "miss" / "example.com"
    assert marker.is_file()
    assert marker.read_bytes() == b""


def test_largest_site_icon_wins(monkeypatch, tmp_path):
    monkeypatch.setattr("lookup.lookup_uri_urls", lambda _name: [])
    html = '<link rel="icon" href="/small.png"><link rel="icon" href="/big.png" sizes="64x64">'

    def fake_fetch(url, deadline):
        assert url == "https://example.com/"
        return 200, {}, html.encode(), url

    def fake_image(url, deadline):
        if url.endswith("/big.png"):
            return _image(40, 20, (0, 0, 255, 255))
        if url.endswith("/small.png"):
            return _image(8, 8, (255, 0, 0, 255))
        return None

    monkeypatch.setattr("lookup.fetch", fake_fetch)
    monkeypatch.setattr("lookup._fetch_image", fake_image)
    png = lookup_domain("example.com", data_root=str(tmp_path))
    canvas = Image.open(io.BytesIO(png))
    assert canvas.size == (128, 128)
    assert canvas.getpixel((64, 64))[:3] == (0, 0, 255)
