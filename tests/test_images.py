"""Image conversion to a 128x128 PNG that fills the canvas."""

import io

from images import CANVAS, to_png128
from PIL import Image


def _png(width, height, color):
    image = Image.new("RGBA", (width, height), color)
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def _open(data):
    image = Image.open(io.BytesIO(data))
    image.load()
    return image


def test_small_icon_is_scaled_up_to_fill():
    out = to_png128(_png(16, 16, (255, 0, 0, 255)))
    assert out is not None
    image = _open(out.png)
    assert image.format == "PNG"
    assert image.size == (CANVAS, CANVAS)
    assert out.area == 16 * 16
    box = image.getchannel("A").getbbox()
    assert (box[2] - box[0], box[3] - box[1]) == (CANVAS, CANVAS)
    assert image.getpixel((0, 0))[:3] == (255, 0, 0)
    assert image.getpixel((CANVAS // 2, CANVAS // 2))[:3] == (255, 0, 0)


def test_narrow_icon_keeps_its_aspect_ratio():
    out = to_png128(_png(32, 16, (0, 0, 255, 255)))
    image = _open(out.png)
    box = image.getchannel("A").getbbox()
    assert (box[2] - box[0], box[3] - box[1]) == (CANVAS, CANVAS // 2)
    assert box[1] == (CANVAS - CANVAS // 2) // 2
    assert image.getpixel((0, 0))[3] == 0
    assert image.getpixel((CANVAS // 2, CANVAS // 2))[:3] == (0, 0, 255)


def test_wide_icon_is_scaled_down_and_centred():
    out = to_png128(_png(300, 100, (0, 0, 255, 255)))
    image = _open(out.png)
    box = image.getchannel("A").getbbox()
    assert box[2] - box[0] == CANVAS
    assert box[3] - box[1] < CANVAS
    assert box[1] > 0
    assert image.getpixel(((box[0] + box[2]) // 2, (box[1] + box[3]) // 2))[:3] == (0, 0, 255)


def test_area_is_the_source_pixel_count():
    out = to_png128(_png(30, 10, (0, 255, 0, 255)))
    assert out.area == 300


def test_svg_and_html_are_rejected():
    assert to_png128(b'<svg xmlns="http://www.w3.org/2000/svg"></svg>') is None
    assert to_png128(b"<?xml version='1.0'?><svg></svg>") is None
    assert to_png128(b"<!DOCTYPE html><html><title>x</title></html>") is None
    assert to_png128(b"") is None


def test_jpeg_is_accepted():
    image = Image.new("RGB", (20, 40), (1, 2, 3))
    buf = io.BytesIO()
    image.save(buf, format="JPEG")
    out = to_png128(buf.getvalue())
    assert out is not None
    assert out.area == 800
    opened = _open(out.png)
    assert opened.size == (CANVAS, CANVAS)
    box = opened.getchannel("A").getbbox()
    assert box[2] - box[0] == 64
    assert box[3] - box[1] == CANVAS
