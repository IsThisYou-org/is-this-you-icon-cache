"""Live lookups. These need internet and are not part of the offline unit run."""

import io

import pytest
from fetch import FetchKind, fetch_site
from images import to_png128
from lookup import ResultKind, lookup_icon
from PIL import Image

pytestmark = pytest.mark.live


def _visible(png: bytes) -> tuple[int, int]:
    image = Image.open(io.BytesIO(png))
    image.load()
    assert image.format == "PNG"
    assert image.size == (128, 128)
    box = image.getchannel("A").getbbox()
    assert box is not None, "icon alpha bbox is empty"
    return box[2] - box[0], box[3] - box[1]


def test_google_com_icon_fills_the_canvas():
    result = lookup_icon("google.com")
    assert result.kind == ResultKind.ICON, "google.com lookup did not return an icon"
    width, height = _visible(result.png)
    assert width >= 96 and height >= 96, f"google.com visible area is {width}x{height}, which does not fill the canvas"


def test_gmail_com_lookup_returns_an_icon():
    result = lookup_icon("gmail.com")
    assert result.kind == ResultKind.ICON, "gmail.com lookup did not return an icon"
    _visible(result.png)


def test_pinterest_com_icon_source_is_larger_than_16px():
    areas = []

    def fetch(url, cross_host="follow", head_only=False):
        got = fetch_site(url, cross_host=cross_host, head_only=head_only)
        if got.kind == FetchKind.OK:
            icon = to_png128(got.body)
            if icon is not None:
                areas.append((url, icon.area))
        return got

    result = lookup_icon("pinterest.com", fetch=fetch)
    assert result.kind == ResultKind.ICON, "pinterest.com lookup did not return an icon"
    assert areas, "pinterest.com did not yield a real icon image"
    url, area = max(areas, key=lambda item: item[1])
    assert area > 16 * 16, f"pinterest.com icon source {url} is {area} pixels, not larger than 16x16"


def test_wechat_com_icon_source_is_larger_than_16px():
    areas = []

    def fetch(url, cross_host="follow", head_only=False):
        got = fetch_site(url, cross_host=cross_host, head_only=head_only)
        if got.kind == FetchKind.OK:
            icon = to_png128(got.body)
            if icon is not None:
                areas.append((url, icon.area))
        return got

    try:
        result = lookup_icon("wechat.com", fetch=fetch)
    except (OSError, TimeoutError):
        pytest.skip("wechat.com lookup failed on the network")
    if result.kind == ResultKind.TEMPORARY:
        pytest.skip("wechat.com lookup failed on the network")
    assert result.kind == ResultKind.ICON, "wechat.com lookup did not return an icon"
    assert areas, "wechat.com did not yield a real icon image"
    url, area = max(areas, key=lambda item: item[1])
    assert area > 16 * 16, f"wechat.com icon source {url} is {area} pixels, not larger than 16x16"


def _has_strong_red(png: bytes) -> bool:
    image = Image.open(io.BytesIO(png))
    image.load()
    if image.mode != "RGBA":
        image = image.convert("RGBA")
    for _count, pixel in image.getcolors(image.size[0] * image.size[1]) or []:
        red, green, blue, alpha = pixel
        if alpha > 128 and red >= 180 and red > green + 80 and red > blue + 80:
            return True
    return False


def test_youtube_com_icon_is_not_the_monochrome_mark():
    try:
        result = lookup_icon("youtube.com")
    except (OSError, TimeoutError):
        pytest.skip("youtube.com lookup failed on the network")
    if result.kind == ResultKind.TEMPORARY:
        pytest.skip("youtube.com lookup failed on the network")
    assert result.kind == ResultKind.ICON, "youtube.com lookup did not return an icon"
    assert _has_strong_red(result.png), "youtube.com icon has no strong red pixels"
