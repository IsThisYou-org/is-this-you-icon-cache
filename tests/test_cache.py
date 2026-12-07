"""Cache files: real icons, empty misses, and nothing on a temporary failure."""

import io

from cachestore import store, write_icon
from lookup import LookupResult, ResultKind
from names import is_valid_dns_name
from PIL import Image


def _png():
    buf = io.BytesIO()
    Image.new("RGBA", (128, 128), (1, 2, 3, 255)).save(buf, format="PNG")
    return buf.getvalue()


def test_store_writes_icons_and_misses_only(tmp_path):
    icons = tmp_path / "icons"
    miss = tmp_path / "miss"
    icons.mkdir()
    miss.mkdir()
    png = _png()
    store("example.com", LookupResult(ResultKind.ICON, png), str(icons), str(miss))
    store("missing.example", LookupResult(ResultKind.MISS), str(icons), str(miss))
    store("flaky.example", LookupResult(ResultKind.TEMPORARY), str(icons), str(miss))

    written = (icons / "example.com.png").read_bytes()
    assert written == png
    assert (icons / "example.com.png").stat().st_mode & 0o777 == 0o644
    assert (miss / "missing.example").is_file()
    assert (miss / "missing.example").stat().st_size == 0
    assert list(icons.iterdir()) == [icons / "example.com.png"]
    assert list(miss.iterdir()) == [miss / "missing.example"]


def test_write_icon_rejects_a_path(tmp_path):
    assert not is_valid_dns_name("../etc/passwd")
    try:
        write_icon("../etc/passwd", b"png", str(tmp_path))
    except ValueError:
        return
    raise AssertionError("bad name was written")
