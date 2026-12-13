"""Reusable visual widgets: large metric tiles + workout-profile bar."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDesktopServices,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import QAbstractButton, QPushButton, QSizePolicy, QWidget

from .. import settings
from . import theme

# ---------------------------------------------------------------------------
# Toggle switch — macOS-style replacement for QCheckBox. Same API
# (isChecked / setChecked / toggled), optional label drawn to the right.
# ---------------------------------------------------------------------------


class ToggleSwitch(QAbstractButton):
    _W, _H = 42, 24

    def __init__(self, text: str = "") -> None:
        super().__init__()
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        # Like every other button: Space is pause/resume, never "click" a focused control.
        self.setFocusPolicy(Qt.NoFocus)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._pos = 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.InOutQuad)
        self.toggled.connect(self._animate)

    def _get_knob(self) -> float:
        return self._pos

    def _set_knob(self, v: float) -> None:
        self._pos = v
        self.update()

    knob = Property(float, _get_knob, _set_knob)

    def _animate(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def setChecked(self, checked: bool) -> None:
        super().setChecked(checked)
        # Programmatic changes (e.g. blocked signals on reset) must still move the knob.
        self._anim.stop()
        self._pos = 1.0 if checked else 0.0
        self.update()

    def sizeHint(self) -> QSize:
        w = self._W
        if self.text():
            w += 10 + self.fontMetrics().horizontalAdvance(self.text())
        return QSize(w, max(self._H, self.fontMetrics().height()))

    def paintEvent(self, _event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        y = (self.height() - self._H) / 2
        track = QRectF(0, y, self._W, self._H)
        off, on = QColor(theme.TEXT_MUTED), QColor(theme.PRIMARY)
        off.setAlpha(110)
        t = self._pos
        color = QColor(
            int(off.red() + (on.red() - off.red()) * t),
            int(off.green() + (on.green() - off.green()) * t),
            int(off.blue() + (on.blue() - off.blue()) * t),
            int(off.alpha() + (on.alpha() - off.alpha()) * t),
        )
        if not self.isEnabled():
            color.setAlpha(color.alpha() // 2)
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(track, self._H / 2, self._H / 2)
        d = self._H - 4
        x = 2 + (self._W - self._H) * t
        p.setBrush(QColor("white"))
        p.drawEllipse(QRectF(x, y + 2, d, d))
        if self.text():
            p.setPen(QColor(theme.TEXT))
            p.drawText(
                QRectF(self._W + 10, 0, self.width() - self._W - 10, self.height()),
                Qt.AlignVCenter | Qt.AlignLeft,
                self.text(),
            )
        p.end()


# ---------------------------------------------------------------------------
# Metric tile — uniform big-number panel, painted with QPainter so the digit
# size auto-fits the available width (no clipping, no jitter as values change).
# ---------------------------------------------------------------------------


class MetricTile(QWidget):
    def __init__(
        self,
        label: str,
        unit: str,
        accent: str,
        *,
        max_chars: int = 4,
    ) -> None:
        super().__init__()
        self._label = label.upper()
        self._unit = unit
        self._accent = accent
        self._value = "—"
        self._max_chars = max_chars
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(180, 240)
        self.setAttribute(Qt.WA_StyledBackground, False)

    # -- public ---------------------------------------------------------

    def set_value(self, txt: str) -> None:
        if txt != self._value:
            self._value = txt
            self.update()

    def set_accent(self, color: str) -> None:
        if color != self._accent:
            self._accent = color
            self.update()

    def set_label(self, label: str) -> None:
        self._label = label.upper()
        self.update()

    def set_unit(self, unit: str) -> None:
        self._unit = unit
        self.update()

    # -- paint ----------------------------------------------------------

    def paintEvent(self, ev: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = self.rect().adjusted(2, 2, -2, -2)

        # Card
        path = QPainterPath()
        path.addRoundedRect(QRectF(rect), 16, 16)
        p.fillPath(path, QBrush(QColor(theme.BG_CARD)))
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.drawPath(path)

        # Accent glow at the top
        glow = QLinearGradient(0, rect.top(), 0, rect.top() + rect.height() * 0.5)
        a1 = QColor(self._accent)
        a1.setAlpha(80)
        a2 = QColor(self._accent)
        a2.setAlpha(0)
        glow.setColorAt(0.0, a1)
        glow.setColorAt(1.0, a2)
        p.fillPath(path, QBrush(glow))

        # Layout zones
        inner = rect.adjusted(18, 16, -18, -16)
        label_rect = QRectF(inner.left(), inner.top(), inner.width(), 22)
        unit_rect = QRectF(inner.left(), inner.bottom() - 22, inner.width(), 22)
        value_rect = QRectF(
            inner.left(),
            label_rect.bottom() + 4,
            inner.width(),
            unit_rect.top() - label_rect.bottom() - 8,
        )

        # Label (small uppercase, accent color)
        label_font = QFont()
        label_font.setPointSizeF(11.0)
        label_font.setWeight(QFont.DemiBold)
        label_font.setLetterSpacing(QFont.AbsoluteSpacing, 1.6)
        p.setFont(label_font)
        p.setPen(QColor(self._accent))
        p.drawText(label_rect, Qt.AlignLeft | Qt.AlignVCenter, self._label)

        # Unit (small, dim)
        unit_font = QFont()
        unit_font.setPointSizeF(13.0)
        unit_font.setWeight(QFont.Medium)
        p.setFont(unit_font)
        p.setPen(QColor(theme.TEXT_MUTED))
        p.drawText(unit_rect, Qt.AlignLeft | Qt.AlignVCenter, self._unit)

        # Value — auto-fit to fill value_rect
        self._paint_autofit_value(p, value_rect)

    def _paint_autofit_value(self, p: QPainter, rect: QRectF) -> None:
        text = self._value if self._value else "—"
        target_w = rect.width()
        target_h = rect.height()
        if target_w <= 0 or target_h <= 0:
            return

        # We size by character count (so layout stays stable as digits change).
        chars = max(len(text), self._max_chars)
        # Heuristic starting point.
        size = max(20.0, min(target_h * 0.95, target_w * 1.7 / chars))

        font = QFont()
        font.setWeight(QFont.Black)
        font.setStyleStrategy(QFont.PreferAntialias)
        # Tighten the digits visually (negative spacing is allowed and looks
        # great on huge numerals).
        font.setLetterSpacing(QFont.PercentageSpacing, 96.0)

        # Binary-ish refinement
        for _ in range(6):
            font.setPointSizeF(size)
            fm = QFontMetrics(font)
            w = fm.horizontalAdvance("0" * chars)
            h = fm.ascent() + fm.descent()
            if w > target_w * 0.98:
                size *= target_w * 0.98 / max(w, 1)
            elif h > target_h * 0.95:
                size *= target_h * 0.95 / max(h, 1)
            else:
                break
        font.setPointSizeF(size)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT))
        p.drawText(rect, Qt.AlignCenter, text)


# ---------------------------------------------------------------------------
# Stepper tile — a MetricTile with small +/− buttons overlaid on the right
# edge (top = +, bottom = −). Used for the ride-wide ERG bias control.
# ---------------------------------------------------------------------------


class StepperTile(MetricTile):
    plus_clicked = Signal()
    minus_clicked = Signal()

    _BTN_SIZE = 32
    _BTN_MARGIN = 12

    def __init__(
        self,
        label: str,
        unit: str,
        accent: str,
        *,
        max_chars: int = 4,
    ) -> None:
        super().__init__(label, unit, accent, max_chars=max_chars)
        self._plus_btn = self._make_btn("+")
        self._minus_btn = self._make_btn("−")
        self._plus_btn.clicked.connect(self.plus_clicked.emit)
        self._minus_btn.clicked.connect(self.minus_clicked.emit)

    def _make_btn(self, txt: str) -> QPushButton:
        b = QPushButton(txt, self)
        b.setFixedSize(self._BTN_SIZE, self._BTN_SIZE)
        b.setCursor(Qt.PointingHandCursor)
        b.setFocusPolicy(Qt.NoFocus)
        b.setStyleSheet(
            f"""
            QPushButton {{
                background-color: rgba(255, 255, 255, 0.05);
                border: 1px solid {theme.BORDER};
                border-radius: {self._BTN_SIZE // 2}px;
                padding: 0;
                color: {theme.TEXT_DIM};
                font-size: 17px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                border-color: {theme.PRIMARY};
                color: {theme.TEXT};
            }}
            QPushButton:pressed {{
                background-color: rgba(255, 255, 255, 0.12);
            }}
            """
        )
        return b

    def resizeEvent(self, ev: QResizeEvent) -> None:
        x = self.width() - self._BTN_SIZE - self._BTN_MARGIN
        self._plus_btn.move(x, self._BTN_MARGIN)
        self._minus_btn.move(x, self.height() - self._BTN_SIZE - self._BTN_MARGIN)
        super().resizeEvent(ev)


# ---------------------------------------------------------------------------
# Workout profile bar (unchanged behavior; same nice paint)
# ---------------------------------------------------------------------------


@dataclass
class ProfileSeg:
    start: float
    end: float
    color: QColor
    label: str
    avg_w: int


def build_profile_segments(workout, ftp: int | None) -> tuple[list[ProfileSeg], int, int]:
    """Flatten a workout into zone-colored bar segments.

    Returns (segments, total_s, peak_w). Ramps are sliced into 6 sub-bars so
    the profile shows the gradient. Shared by WorkoutBar and the ride summary.
    """
    segments: list[ProfileSeg] = []
    t = 0.0
    peak = 1
    ftp = ftp or settings.get_ftp()
    for step in workout.steps:
        if step.kind == "steady":
            w = step.watts_at(0, ftp)
            color = theme.zone_color_for_watts(w, ftp)
            segments.append(ProfileSeg(t, t + step.duration_s, color, step.label or "steady", w))
            peak = max(peak, w)
        elif step.kind == "ramp":
            a = step.watts_at(0, ftp)
            b = step.watts_at(step.duration_s, ftp)
            slices = 6
            for i in range(slices):
                f0 = i / slices
                f1 = (i + 1) / slices
                avg_w = int(round(a + (b - a) * (f0 + f1) / 2))
                color = theme.zone_color_for_watts(avg_w, ftp)
                segments.append(
                    ProfileSeg(
                        t + step.duration_s * f0,
                        t + step.duration_s * f1,
                        color,
                        step.label or "ramp",
                        avg_w,
                    )
                )
                peak = max(peak, avg_w)
        else:
            color = QColor(theme.BORDER)
            segments.append(ProfileSeg(t, t + step.duration_s, color, step.label or "free", 0))
        t += step.duration_s
    return segments, max(int(t), 1), peak


_Seg = ProfileSeg  # back-compat alias


class WorkoutBar(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(96)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._segments: list[_Seg] = []
        self._max_w: int = 1
        self._total_s: int = 0
        self._progress_s: float = 0.0
        self._current_step: int = -1
        self._show_cursor: bool = False
        self._ftp: int | None = None

    def set_workout(self, workout, ftp: int | None = None) -> None:
        self._ftp = ftp or settings.get_ftp()
        self._segments, self._total_s, peak = build_profile_segments(workout, self._ftp)
        self._max_w = max(peak, 1)
        self._progress_s = 0.0
        self._current_step = -1
        self._show_cursor = False
        self.update()

    def set_progress(self, elapsed_s: float, current_step_idx: int) -> None:
        self._progress_s = max(0.0, min(float(elapsed_s), float(self._total_s)))
        self._current_step = current_step_idx
        self._show_cursor = True
        self.update()

    def clear_progress(self) -> None:
        self._show_cursor = False
        self._current_step = -1
        self._progress_s = 0.0
        self.update()

    def paintEvent(self, ev: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = self.rect().adjusted(2, 2, -2, -2)

        p.setBrush(QBrush(QColor(theme.BG_CARD)))
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.drawRoundedRect(QRectF(rect), 12, 12)

        if not self._segments or self._total_s <= 0:
            p.setPen(QColor(theme.TEXT_MUTED))
            p.drawText(rect, Qt.AlignCenter, "No steps yet")
            return

        inner = rect.adjusted(8, 10, -8, -22)
        baseline_y = inner.bottom()
        full_w = inner.width()

        grid_pen = QPen(QColor(255, 255, 255, 18))
        grid_pen.setWidth(1)
        p.setPen(grid_pen)
        for frac in (0.25, 0.5, 0.75):
            y = baseline_y - inner.height() * frac
            p.drawLine(QPointF(inner.left(), y), QPointF(inner.right(), y))

        for seg in self._segments:
            x0 = inner.left() + full_w * (seg.start / self._total_s)
            x1 = inner.left() + full_w * (seg.end / self._total_s)
            h = inner.height() * (seg.avg_w / self._max_w) if seg.avg_w > 0 else 6
            h = max(h, 4)
            r = QRectF(x0, baseline_y - h, max(1.0, x1 - x0 - 1.0), h)
            top_color = QColor(seg.color)
            bot_color = QColor(seg.color)
            bot_color.setAlpha(170)
            grad = QLinearGradient(QPointF(0, r.top()), QPointF(0, r.bottom()))
            grad.setColorAt(0.0, top_color)
            grad.setColorAt(1.0, bot_color)
            p.setBrush(QBrush(grad))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(r, 3, 3)

        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.drawLine(QPointF(inner.left(), baseline_y + 0.5), QPointF(inner.right(), baseline_y + 0.5))

        if self._show_cursor:
            cx = inner.left() + full_w * (self._progress_s / self._total_s)
            shade = QColor(255, 255, 255, 18)
            p.fillRect(QRectF(inner.left(), inner.top(), cx - inner.left(), inner.height()), shade)
            cursor_pen = QPen(QColor("#ffffff"), 2)
            p.setPen(cursor_pen)
            p.drawLine(QPointF(cx, inner.top()), QPointF(cx, baseline_y))

        p.setPen(QColor(theme.TEXT_MUTED))
        f = p.font()
        f.setPointSize(9)
        p.setFont(f)
        fm = QFontMetrics(f)
        total_min = self._total_s // 60
        mid_min = self._total_s // 120
        labels = [
            (inner.left(), "0:00"),
            (inner.left() + full_w / 2, f"{mid_min}:{(self._total_s // 2) % 60:02d}"),
            (inner.right(), f"{total_min}:{self._total_s % 60:02d}"),
        ]
        for x, txt in labels:
            tw = fm.horizontalAdvance(txt)
            tx = x - tw / 2
            tx = max(rect.left() + 6, min(tx, rect.right() - tw - 6))
            p.drawText(QPointF(tx, baseline_y + 14), txt)


# ---------------------------------------------------------------------------
# Sound helper — non-blocking macOS system sounds
# ---------------------------------------------------------------------------


_SOUND_DIR = Path("/System/Library/Sounds")


def play_system_sound(name: str) -> None:
    """Play a macOS system sound (e.g. 'Tink', 'Glass', 'Hero') asynchronously."""
    path = _SOUND_DIR / f"{name}.aiff"
    if not path.exists():
        return
    try:
        subprocess.Popen(
            ["afplay", str(path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        pass


STRAVA_UPLOAD_URL = "https://www.strava.com/upload/select"


def open_strava_upload(fit_path: Path | None) -> None:
    """Open Strava's upload page and reveal the FIT in Finder, ready to drag in."""
    QDesktopServices.openUrl(QUrl(STRAVA_UPLOAD_URL))
    if fit_path is not None and fit_path.exists():
        try:
            subprocess.Popen(["open", "-R", str(fit_path)])
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Back-compat aliases — older imports still reference HeroTile / Tile names.
# ---------------------------------------------------------------------------

Tile = MetricTile
HeroTile = MetricTile


class PowerSparkline(QWidget):
    """Tiny power-over-time line (no axes) so rides are recognisable at a glance."""

    def __init__(self, trace: list[int] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._trace = trace or []
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def set_trace(self, trace: list[int] | None) -> None:
        self._trace = trace or []
        self.update()

    def paintEvent(self, ev: QPaintEvent) -> None:
        if len(self._trace) < 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 2, -1, -1)
        top = max(self._trace) or 1
        step = r.width() / (len(self._trace) - 1)
        pts = [
            QPointF(r.left() + i * step, r.bottom() - r.height() * w / top) for i, w in enumerate(self._trace)
        ]
        line = QPainterPath(pts[0])
        for pt in pts[1:]:
            line.lineTo(pt)
        fill = QPainterPath(line)
        fill.lineTo(r.right(), r.bottom())
        fill.lineTo(r.left(), r.bottom())
        fill.closeSubpath()
        color = QColor(theme.ACCENT_POWER)
        grad = QLinearGradient(0, r.top(), 0, r.bottom())
        faint = QColor(color)
        faint.setAlpha(70)
        grad.setColorAt(0, faint)
        faint.setAlpha(0)
        grad.setColorAt(1, faint)
        p.fillPath(fill, QBrush(grad))
        p.setPen(QPen(color, 1.5))
        p.drawPath(line)
        p.end()
