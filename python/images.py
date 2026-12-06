"""Turn a downloaded icon into a 128x128 PNG."""

import io

from PIL import Image

Image.MAX_IMAGE_PIXELS = 16_000_000

ICON_PX = 128


def open_icon(data: bytes):
    """Return an RGBA image, or None when the bytes are not a usable icon.

    ICO files contribute their largest frame. SVG is not accepted.
    """
    if not data:
        return None
    try:
        source = Image.open(io.BytesIO(data))
        source.load()
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
    frame = None
    try:
        frame = _largest_frame(source) if source.format == "ICO" else source.copy()
        if frame is None or frame.size[0] < 1 or frame.size[1] < 1:
            return None
        return frame.convert("RGBA")
    except (OSError, ValueError):
        return None
    finally:
        source.close()
        if frame is not None:
            frame.close()


def render_128(image) -> bytes | None:
    """Scale ``image`` to fit in 128x128 and centre it on a transparent canvas."""
    try:
        fitted = image.copy()
        fitted.thumbnail((ICON_PX, ICON_PX), Image.Resampling.LANCZOS)
        canvas = Image.new("RGBA", (ICON_PX, ICON_PX), (0, 0, 0, 0))
        left = (ICON_PX - fitted.width) // 2
        top = (ICON_PX - fitted.height) // 2
        canvas.paste(fitted, (left, top))
        out = io.BytesIO()
        canvas.save(out, format="PNG")
        return out.getvalue()
    except (OSError, ValueError):
        return None


def _largest_frame(image):
    best = None
    best_area = -1
    frames = getattr(image, "n_frames", 1)
    for index in range(frames):
        image.seek(index)
        area = image.size[0] * image.size[1]
        if area > best_area:
            if best is not None:
                best.close()
            best = image.copy()
            best_area = area
    return best
