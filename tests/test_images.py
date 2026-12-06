import io

from images import open_icon, render_128
from PIL import Image


def _png(width, height, color) -> bytes:
    image = Image.new("RGBA", (width, height), color)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def test_render_keeps_aspect_and_pads_with_transparency():
    image = open_icon(_png(10, 40, (255, 0, 0, 255)))
    assert image is not None
    assert image.size == (10, 40)
    png = render_128(image)
    assert png is not None
    canvas = Image.open(io.BytesIO(png))
    assert canvas.size == (128, 128)
    assert canvas.mode == "RGBA"
    assert canvas.getpixel((0, 0))[3] == 0
    assert canvas.getpixel((127, 127))[3] == 0
    # 10x40 scales to 32x128 and is centred horizontally.
    assert canvas.getpixel((64, 64)) == (255, 0, 0, 255)
    assert canvas.getpixel((0, 64))[3] == 0


def test_html_and_svg_are_not_icons():
    assert open_icon(b"<!doctype html><title>challenge</title>") is None
    assert open_icon(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>") is None
    assert open_icon(b"") is None


def test_jpeg_becomes_png():
    image = Image.new("RGB", (8, 8), (0, 128, 0))
    out = io.BytesIO()
    image.save(out, format="JPEG")
    opened = open_icon(out.getvalue())
    assert opened is not None
    png = render_128(opened)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
