from __future__ import annotations

import sys

import pytest

from trainer import icon


def test_icon_renders_at_any_size():
    for size in (16, 512, 1024):
        img = icon.render(size)
        assert img.width() == img.height() == size
        assert img.pixelColor(size // 2, size // 2).alpha() > 0  # not blank
        assert img.pixelColor(0, 0).alpha() == 0  # transparent corner


@pytest.mark.skipif(sys.platform != "darwin", reason="iconutil is macOS only")
def test_write_icns(tmp_path):
    out = icon.write_icns(tmp_path / "app.icns")
    assert out.read_bytes()[:4] == b"icns"
