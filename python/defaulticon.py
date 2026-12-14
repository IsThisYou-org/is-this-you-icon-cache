"""The 128x128 PNG served when a name has no icon.

Drawn here with Pillow. It is a circle with a meridian and an equator, not a
copied mark. The container builds the file from `write_default_icon`.
"""

from images import CANVAS
from PIL import Image, ImageDraw

_FILL = (70, 104, 124, 255)
_LINE = (232, 236, 239, 255)


def render_default_icon() -> Image.Image:
    """A neutral globe on a transparent 128x128 canvas."""
    scale = 4
    size = CANVAS * scale
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    margin = 8 * scale
    edge = size - 1 - margin
    draw.ellipse((margin, margin, edge, edge), fill=_FILL)
    inset = 28 * scale
    stroke = 3 * scale
    draw.ellipse((inset, margin, size - 1 - inset, edge), outline=_LINE, width=stroke)
    mid = size // 2
    draw.line((margin, mid, edge, mid), fill=_LINE, width=stroke)
    draw.line((mid, margin, mid, edge), fill=_LINE, width=stroke)
    return image.resize((CANVAS, CANVAS), Image.Resampling.LANCZOS)


def write_default_icon(path: str) -> None:
    """Write the globe to `path`."""
    if not isinstance(path, str) or not path.strip():
        raise ValueError("path must be a non-empty file path")
    render_default_icon().save(path, format="PNG")
