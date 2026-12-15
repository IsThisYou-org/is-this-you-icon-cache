"""The image build downloads carried icons, checks the pinned hash, and scales them."""

import hashlib
import io
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pytest
from images import CANVAS
from PIL import Image
from prepare_carried import _HTTPSOnly, download, parse_lines, prepare

_LIST = """
# comment
linkedin.com {digest} https://content.linkedin.com/in-logo.zip in-logo/LI-In-Bug.png

example.org {other} https://cdn.example/mark.png -
"""

ROOT = Path(__file__).resolve().parents[1]


def _png(width, height, color):
    image = Image.new("RGBA", (width, height), color)
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def _zip(members):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return buf.getvalue()


def test_repository_list_pins_the_official_linkedin_logo():
    rows = parse_lines((ROOT / "etc" / "carried.txt").read_text(encoding="utf-8"))
    assert rows == [(
        "linkedin.com",
        "32c4b7bbf902c1d957881e2eca16bc765891dc86da8ce4d416a849f161222a87",
        "https://content.linkedin.com/content/dam/me/business/en-us/amp/xbu/linkedin-revised-brand-guidelines/logos/in-logo.zip",
        "in-logo/LI-In-Bug.png",
    )]


def test_prepare_scales_a_zip_member_and_a_direct_image(tmp_path):
    wide = _png(635, 540, (40, 103, 178, 255))
    square = _png(16, 16, (1, 2, 3, 255))
    blob = _zip({"in-logo/LI-In-Bug.png": wide, "in-logo/other.png": b"nope"})
    files = {
        "https://content.linkedin.com/in-logo.zip": blob,
        "https://cdn.example/mark.png": square,
    }
    text = _LIST.format(digest=hashlib.sha256(blob).hexdigest(), other=hashlib.sha256(square).hexdigest())
    written = prepare(text, str(tmp_path / "out"), fetch=lambda url: files[url])
    assert [Path(path).name for path in written] == ["linkedin.com.png", "example.org.png"]
    linkedin = Image.open(written[0])
    linkedin.load()
    assert linkedin.format == "PNG"
    assert linkedin.size == (CANVAS, CANVAS)
    box = linkedin.getchannel("A").getbbox()
    assert box[2] - box[0] == CANVAS
    assert box[3] - box[1] < CANVAS
    assert linkedin.getpixel((0, 0))[3] == 0
    direct = Image.open(written[1])
    direct.load()
    assert direct.size == (CANVAS, CANVAS)
    assert direct.getpixel((0, 0))[:3] == (1, 2, 3)


def test_hash_mismatch_fails(tmp_path):
    raw = _png(8, 8, (9, 9, 9, 255))
    text = "example.org " + ("0" * 64) + " https://cdn.example/mark.png -\n"
    with pytest.raises(ValueError, match="sha256"):
        prepare(text, str(tmp_path), fetch=lambda _url: raw)
    assert list(tmp_path.glob("*.png")) == []


def test_missing_member_fails(tmp_path):
    blob = _zip({"other.png": _png(4, 4, (1, 1, 1, 255))})
    text = "example.org " + hashlib.sha256(blob).hexdigest() + " https://cdn.example/a.zip mark.png\n"
    with pytest.raises(ValueError, match="archive has no"):
        prepare(text, str(tmp_path), fetch=lambda _url: blob)


def test_bad_list_lines_fail():
    with pytest.raises(ValueError, match="bare DNS name"):
        parse_lines("www.linkedin.com " + ("a" * 64) + " https://cdn.example/a.zip mark.png\n")
    with pytest.raises(ValueError, match="https"):
        parse_lines("example.org " + ("a" * 64) + " http://cdn.example/a.png -\n")
    with pytest.raises(ValueError, match="member"):
        parse_lines("example.org " + ("ab" * 32) + " https://cdn.example/a.zip ../secret.png\n")
    with pytest.raises(ValueError, match="no carried icons"):
        parse_lines("# nothing\n")
    with pytest.raises(ValueError, match="duplicate"):
        line = "example.org " + ("ab" * 32) + " https://cdn.example/a.png -\n"
        parse_lines(line + line)


def test_download_rejects_a_non_https_url():
    with pytest.raises(ValueError, match="https"):
        download("http://cdn.example/mark.png")


def test_redirect_must_stay_https():
    handler = _HTTPSOnly()
    request = urllib.request.Request("https://cdn.example/a.zip")
    with pytest.raises(urllib.error.HTTPError):
        handler.redirect_request(request, None, 302, "Found", {}, "http://cdn.example/a.zip")
    redirected = handler.redirect_request(request, None, 302, "Found", {}, "https://cdn.example/b.zip")
    assert redirected.full_url == "https://cdn.example/b.zip"
