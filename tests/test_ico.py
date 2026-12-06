import io

from images import open_icon
from PIL import Image


def test_ico_uses_the_largest_frame():
    image = Image.new("RGBA", (64, 64), (0, 0, 255, 255))
    out = io.BytesIO()
    image.save(out, format="ICO", sizes=[(16, 16), (64, 64)])
    opened = open_icon(out.getvalue())
    assert opened is not None
    assert opened.size == (64, 64)
    assert opened.getpixel((32, 32))[:3] == (0, 0, 255)


def test_png_payload_named_as_an_icon_still_opens():
    image = Image.new("RGBA", (20, 10), (1, 2, 3, 255))
    out = io.BytesIO()
    image.save(out, format="PNG")
    opened = open_icon(out.getvalue())
    assert opened is not None
    assert opened.size == (20, 10)
