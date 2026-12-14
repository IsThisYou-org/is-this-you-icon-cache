"""Convert a downloaded icon into a 128x128 PNG.

The source is scaled to fill the canvas on its longer side, keeping the aspect ratio.
Larger sources are scaled down and smaller ones are scaled up, with LANCZOS.
The canvas is always 128x128. Any leftover margin is transparent.
SVG is skipped. An ICO contributes its largest frame.
"""

import io
from dataclasses import dataclass

from PIL import Image

CANVAS = 128


@dataclass(frozen=True)
class IconImage:
    png: bytes
    area: int


def _looks_like_svg(data: bytes) -> bool:
    head = data.lstrip()[:512].lower()
    if head.startswith((b"<svg", b"<?xml")):
        return b"<svg" in head
    return False


def _largest_ico(image: Image.Image) -> Image.Image:
    ico = getattr(image, "ico", None)
    sizes = list(ico.sizes()) if ico is not None and hasattr(ico, "sizes") else []
    if not sizes:
        return image
    largest = max(sizes, key=lambda item: item[0] * item[1])
    image.size = largest
    image.load()
    return image


def to_png128(data: bytes) -> IconImage | None:
    """Return a 128x128 PNG, or None when Pillow cannot use `data` as an icon."""
    if not data or _looks_like_svg(data):
        return None
    try:
        image = Image.open(io.BytesIO(data))
        if (image.format or "").upper() == "SVG":
            return None
        if image.format == "ICO":
            image = _largest_ico(image)
        else:
            image.load()
    except (OSError, ValueError, Image.DecompressionBombError):
        return None

    rgba = image.convert("RGBA")
    width, height = rgba.size
    if width < 1 or height < 1:
        return None
    area = width * height
    scale = min(CANVAS / width, CANVAS / height)
    new_width = max(1, round(width * scale))
    new_height = max(1, round(height * scale))
    if (new_width, new_height) != (width, height):
        rgba = rgba.resize((new_width, new_height), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    left = (CANVAS - new_width) // 2
    top = (CANVAS - new_height) // 2
    canvas.paste(rgba, (left, top), rgba)
    out = io.BytesIO()
    canvas.save(out, format="PNG")
    return IconImage(png=out.getvalue(), area=area)
