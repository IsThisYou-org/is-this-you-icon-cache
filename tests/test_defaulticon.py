"""The built-in miss icon is a 128x128 globe drawn in this repository."""

import pytest
from defaulticon import render_default_icon, write_default_icon
from images import CANVAS


def test_default_icon_is_a_globe_on_the_canvas():
    image = render_default_icon()
    assert image.size == (CANVAS, CANVAS)
    assert image.mode == "RGBA"
    assert image.getpixel((0, 0))[3] < 16
    assert image.getpixel((CANVAS - 1, 0))[3] < 16
    centre = image.getpixel((CANVAS // 2, CANVAS // 2))
    assert centre[3] > 200
    edge = image.getpixel((CANVAS // 2, 4))
    assert edge[3] < 16


def test_path_must_be_a_non_empty_file_path(tmp_path):
    with pytest.raises(ValueError, match="path"):
        write_default_icon("")
    with pytest.raises(ValueError, match="path"):
        write_default_icon("   ")
    destination = tmp_path / "default-icon.png"
    write_default_icon(str(destination))
    assert destination.stat().st_size > 0
