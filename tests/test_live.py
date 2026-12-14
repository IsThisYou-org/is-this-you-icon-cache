"""Live lookups. These need internet and are not part of the offline unit run."""

import io

import pytest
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
