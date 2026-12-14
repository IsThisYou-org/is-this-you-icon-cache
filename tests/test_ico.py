"""ICO handling keeps the largest frame, then scales it to fill the canvas."""

import io

from images import to_png128
from PIL import Image


def _ico():
    large = Image.new("RGBA", (64, 64), (0, 255, 0, 255))
    small = Image.new("RGBA", (16, 16), (255, 0, 0, 255))
    buf = io.BytesIO()
    large.save(buf, format="ICO", append_images=[small], sizes=[(64, 64), (16, 16)])
    return buf.getvalue()


def test_largest_frame_is_used():
    out = to_png128(_ico())
    assert out is not None
    assert out.area == 64 * 64
    image = Image.open(io.BytesIO(out.png))
    image.load()
    box = image.getchannel("A").getbbox()
    assert (box[2] - box[0], box[3] - box[1]) == (128, 128)
    centre = ((box[0] + box[2]) // 2, (box[1] + box[3]) // 2)
    assert image.getpixel(centre)[:3] == (0, 255, 0)
    assert image.getpixel((0, 0))[:3] == (0, 255, 0)
