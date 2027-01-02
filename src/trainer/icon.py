"""The app icon, drawn in code so the window icon and the packaged .icns/.ico match."""

from __future__ import annotations

import math
import shutil
import subprocess
import tempfile
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPainterPath, QPixmap, QTransform

_DESIGN = 512  # coordinates below are on a 512 px canvas

# Sizes macOS expects in an .iconset: (points, scale) -> icon_<pt>x<pt>[@2x].png
_ICONSET_SIZES = [
    (16, 1),
    (16, 2),
    (32, 1),
    (32, 2),
    (128, 1),
    (128, 2),
    (256, 1),
    (256, 2),
    (512, 1),
    (512, 2),
]


# The logo is a chainring with a crank arm pointing down to the right.
_AXLE = QPointF(230, 230)
_ARM_LENGTH = 206


def _arm(axle_r: float, pedal_r: float) -> QPainterPath:
    """Two circles joined by the straight lines that touch both."""
    lean = math.degrees(math.acos((axle_r - pedal_r) / _ARM_LENGTH))
    path = QPainterPath()
    path.arcMoveTo(QRectF(-axle_r, -axle_r, 2 * axle_r, 2 * axle_r), lean)
    path.arcTo(QRectF(-axle_r, -axle_r, 2 * axle_r, 2 * axle_r), lean, 360 - 2 * lean)
    path.arcTo(QRectF(_ARM_LENGTH - pedal_r, -pedal_r, 2 * pedal_r, 2 * pedal_r), -lean, 2 * lean)
    path.closeSubpath()
    return QTransform().translate(_AXLE.x(), _AXLE.y()).rotate(45).map(path)


def render(size: int) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / _DESIGN, size / _DESIGN)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#1f2937"))
    p.drawRoundedRect(QRectF(32, 32, _DESIGN - 64, _DESIGN - 64), 100, 100)
    p.setBrush(QColor("#f59e0b"))
    p.drawEllipse(_AXLE, 116, 116)
    for i in range(16):
        if i in (1, 2, 3):  # behind the arm, where only slivers would show
            continue
        p.save()
        p.translate(_AXLE)
        p.rotate(i * 360 / 16)
        p.drawRoundedRect(QRectF(78, -13, 60, 26), 7, 7)
        p.restore()
    p.setBrush(QColor("#1f2937"))
    p.drawPath(_arm(66, 50))  # the gap around the arm
    p.setBrush(QColor("#f9fafb"))
    p.drawPath(_arm(46, 30))
    p.setBrush(QColor("#1f2937"))
    p.drawEllipse(_AXLE, 18, 18)
    p.end()
    return img


def make_icon() -> QIcon:
    return QIcon(QPixmap.fromImage(render(_DESIGN)))


def write_icns(out_path: Path) -> Path:
    """Write a macOS .icns (needs Apple's `iconutil`, so macOS only)."""
    iconutil = shutil.which("iconutil")
    if not iconutil:
        raise RuntimeError("iconutil not found; .icns files can only be built on macOS")
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "icon.iconset"
        iconset.mkdir()
        for points, scale in _ICONSET_SIZES:
            suffix = "@2x" if scale == 2 else ""
            render(points * scale).save(str(iconset / f"icon_{points}x{points}{suffix}.png"))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([iconutil, "-c", "icns", "-o", str(out_path), str(iconset)], check=True)
    return out_path


def write_ico(out_path: Path) -> Path:
    """Write a Windows .ico (256 px, which Windows scales down)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if not render(256).save(str(out_path), "ICO"):
        raise RuntimeError(f"Qt couldn't write {out_path} (missing ICO image plugin?)")
    return out_path
