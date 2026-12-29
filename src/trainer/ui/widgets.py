"""Reusable visual widgets: large metric tiles + workout-profile bar."""

from __future__ import annotations

import html
import logging
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QDesktopServices,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import QAbstractButton, QPushButton, QSizePolicy, QToolTip, QWidget

from .. import settings
from ..workout.runner import BIAS_MIN_TARGET_W
from . import theme
from .trend import Trend

log = logging.getLogger(__name__)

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
        self._trend: Trend | None = None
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
        self._paint_trend(
            p, QRectF(inner.left(), inner.top() + inner.height() * 0.55, inner.width(), inner.height() * 0.45)
        )
        self._paint_autofit_value(p, value_rect)

    def set_trend(self, trend: Trend | None) -> None:
        """Faint background graph of recent values; repaint with update() after pushing samples."""
        self._trend = trend
        self.update()

    def _paint_trend(self, p: QPainter, r: QRectF) -> None:
        trend = self._trend
        rng = trend.y_range() if trend is not None else None
        if rng is None:
            return
        lo, hi = rng
        n = trend.window
        step = r.width() / max(n - 1, 1)
        x0 = r.right() - (len(trend.values) - 1) * step  # newest sample at the right edge

        def runs(seq) -> list[list[QPointF]]:
            out: list[list[QPointF]] = [[]]
            for i, v in enumerate(seq):
                if v is None:
                    if out[-1]:
                        out.append([])
                    continue
                y = r.bottom() - r.height() * (v - lo) / (hi - lo)
                out[-1].append(QPointF(x0 + i * step, y))
            return [pts for pts in out if pts]

        color = QColor(self._accent)
        for pts in runs(trend.values):
            line = QPainterPath(pts[0])
            for pt in pts[1:]:
                line.lineTo(pt)
            fill = QPainterPath(line)
            fill.lineTo(pts[-1].x(), r.bottom())
            fill.lineTo(pts[0].x(), r.bottom())
            fill.closeSubpath()
            grad = QLinearGradient(0, r.top(), 0, r.bottom())
            faint = QColor(color)
            faint.setAlpha(40)
            grad.setColorAt(0, faint)
            faint.setAlpha(0)
            grad.setColorAt(1, faint)
            p.fillPath(fill, QBrush(grad))
            stroke = QColor(color)
            stroke.setAlpha(110)
            p.setPen(QPen(stroke, 1.5))
            if len(pts) == 1:
                p.drawPoint(pts[0])
            else:
                p.drawPath(line)

        target_color = QColor(theme.TEXT_MUTED)
        target_color.setAlpha(140)
        pen = QPen(target_color, 1)
        pen.setStyle(Qt.DashLine)
        p.setPen(pen)
        for pts in runs(trend.targets):
            if len(pts) == 1:
                continue
            line = QPainterPath(pts[0])
            for pt in pts[1:]:
                line.lineTo(pt)
            p.drawPath(line)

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


def _fmt_clock(secs: float) -> str:
    s = max(0, int(round(secs)))
    if s >= 3600:
        return f"{s // 3600}:{(s % 3600) // 60:02d}:{s % 60:02d}"
    return f"{s // 60}:{s % 60:02d}"


def _fmt_pct(pct: float) -> str:
    return f"{round(pct, 1):g}"


class WorkoutBar(QWidget):
    """Zone-coloured workout profile with an optional progress cursor.

    With ``hover_info`` the bar highlights the step under the mouse and shows a
    tooltip with its label, targets, duration and (during a ride) when it runs.
    """

    def __init__(self, *, hover_info: bool = False) -> None:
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
        self._workout = None
        self._step_spans: list[tuple[int, int]] = []  # (start_s, end_s) per workout step
        self._bias_w: int = 0
        self._open_ended: bool = False
        self._extra_step: int = -1
        self._hover_info = hover_info
        self._hover_step: int = -1
        self.setMouseTracking(hover_info)

    def set_workout(self, workout, ftp: int | None = None) -> None:
        self._ftp = ftp or settings.get_ftp()
        self._segments, self._total_s, peak = build_profile_segments(workout, self._ftp)
        self._max_w = max(peak, 1)
        self._workout = workout
        self._step_spans = []
        t = 0
        for step in workout.steps:
            self._step_spans.append((t, t + step.duration_s))
            t += step.duration_s
        self._hover_step = -1
        self._progress_s = 0.0
        self._current_step = -1
        self._show_cursor = False
        self.update()

    def set_bias(self, bias_w: int) -> None:
        """Ride-wide ERG bias, shown next to the planned targets in the hover tooltip."""
        self._bias_w = bias_w
        self._refresh_tooltip()

    def set_open_ended(self, on: bool, extra_step: int = -1) -> None:
        """Keep riding is on: the shown end time is a minimum. `extra_step` is the growing block, if any."""
        if (on, extra_step) != (self._open_ended, self._extra_step):
            self._open_ended, self._extra_step = on, extra_step
            self.update()
            self._refresh_tooltip()

    def set_progress(self, elapsed_s: float, current_step_idx: int) -> None:
        self._progress_s = max(0.0, min(float(elapsed_s), float(self._total_s)))
        self._current_step = current_step_idx
        self._show_cursor = True
        self.update()
        self._refresh_tooltip()  # keeps "starts in" / "left" ticking while hovered

    def clear_progress(self) -> None:
        self._show_cursor = False
        self._current_step = -1
        self._progress_s = 0.0
        self.update()

    # -- hover ------------------------------------------------------------

    def _inner_rect(self) -> QRect:
        """Plot area for the step bars (inside the card, above the time labels)."""
        return self.rect().adjusted(2, 2, -2, -2).adjusted(8, 10, -8, -22)

    def _step_at(self, x: float) -> int:
        """Workout step index under widget x, or -1."""
        inner = self._inner_rect()
        if not self._step_spans or self._total_s <= 0 or inner.width() <= 0:
            return -1
        if not inner.left() <= x <= inner.left() + inner.width():
            return -1
        t = (x - inner.left()) / inner.width() * self._total_s
        for i, (_, end) in enumerate(self._step_spans):
            if t < end:
                return i
        return len(self._step_spans) - 1

    def mouseMoveEvent(self, ev: QMouseEvent) -> None:
        if self._hover_info:
            idx = self._step_at(ev.position().x())
            if idx != self._hover_step:
                self._hover_step = idx
                self.update()
            self._show_tooltip(ev.globalPosition().toPoint())
        super().mouseMoveEvent(ev)

    def leaveEvent(self, ev) -> None:
        if self._hover_step != -1:
            self._hover_step = -1
            self.update()
            QToolTip.hideText()
        super().leaveEvent(ev)

    def _refresh_tooltip(self) -> None:
        if self._hover_step >= 0 and self.underMouse():
            self._show_tooltip(QCursor.pos())

    def _show_tooltip(self, global_pos: QPoint) -> None:
        if self._hover_step < 0:
            QToolTip.hideText()
            return
        # Same text → Qt leaves the tip where it is, so it doesn't chase the cursor.
        QToolTip.showText(global_pos, self.step_tooltip(self._hover_step), self)

    def step_tooltip(self, idx: int) -> str:
        """Rich-text summary of workout step `idx` for the hover tooltip."""
        step = self._workout.steps[idx]
        start, end = self._step_spans[idx]
        ftp = self._ftp or settings.get_ftp()
        muted = theme.TEXT_MUTED
        dim = theme.TEXT_DIM

        def zone(watts: int) -> str:
            i = theme.zone_index_for_watts(watts, ftp)
            if i is None:
                return ""
            return f"<span style='color:{theme.ZONE_COLORS[i][0]}'>●</span> Z{i + 1}"

        title = html.escape(step.label or step.kind.capitalize())
        lines = [
            f"<b>{title}</b>&nbsp;&nbsp;<span style='color:{muted}'>"
            f"Step {idx + 1}/{len(self._workout.steps)}</span>"
        ]
        if step.kind == "steady":
            w = step.watts_at(0, ftp)
            zi = theme.zone_index_for_watts(w, ftp)
            zone_name = f" {theme.ZONE_NAMES[zi]}" if zi is not None else ""
            lines.append(f"<b>{w} W</b> · {_fmt_pct(step.pct_at(0))}% FTP · {zone(w)}{zone_name}")
            targets = [w]
        elif step.kind == "ramp":
            a, b = step.watts_at(0, ftp), step.watts_at(step.duration_s, ftp)
            pa, pb = step.pct_at(0), step.pct_at(step.duration_s)
            zones = zone(a) if zone(a) == zone(b) else f"{zone(a)} → {zone(b)}"
            lines.append(f"<b>{a} → {b} W</b> · {_fmt_pct(pa)} → {_fmt_pct(pb)}% FTP · {zones}")
            targets = [a, b]
        else:
            lines.append("Free ride · no ERG target")
            targets = []
        if targets and self._bias_w:
            biased = " → ".join(str(max(BIAS_MIN_TARGET_W, w + self._bias_w)) for w in targets)
            lines.append(f"<span style='color:{dim}'>{biased} W with {self._bias_w:+d} W bias</span>")
        lines.append(
            f"{_fmt_clock(step.duration_s)}&nbsp;&nbsp;<span style='color:{muted}'>"
            f"{_fmt_clock(start)} – {_fmt_clock(end)}</span>"
        )
        if self._show_cursor:
            if idx == self._current_step and self._open_ended and idx == self._extra_step:
                status = f"<span style='color:{theme.PRIMARY}'>Now · grows until you stop</span>"
            elif idx == self._current_step:
                status = f"<span style='color:{theme.PRIMARY}'>Now · {_fmt_clock(end - self._progress_s)} left</span>"
            elif idx < self._current_step:
                status = f"<span style='color:{muted}'>Done</span>"
            else:
                status = f"<span style='color:{dim}'>Starts in {_fmt_clock(start - self._progress_s)}</span>"
            lines.append(status)
        return "<qt><div style='white-space:pre'>" + "<br>".join(lines) + "</div></qt>"

    # -- paint ------------------------------------------------------------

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

        inner = self._inner_rect()
        baseline_y = inner.bottom()
        full_w = inner.width()

        grid_pen = QPen(QColor(255, 255, 255, 18))
        grid_pen.setWidth(1)
        p.setPen(grid_pen)
        for frac in (0.25, 0.5, 0.75):
            y = baseline_y - inner.height() * frac
            p.drawLine(QPointF(inner.left(), y), QPointF(inner.right(), y))

        if 0 <= self._hover_step < len(self._step_spans):
            start, end = self._step_spans[self._hover_step]
            x0 = inner.left() + full_w * (start / self._total_s)
            x1 = inner.left() + full_w * (end / self._total_s)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 26))
            p.drawRoundedRect(QRectF(x0, inner.top(), max(1.0, x1 - x0 - 1.0), inner.height()), 3, 3)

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
            (inner.right(), f"{total_min}:{self._total_s % 60:02d}{'+' if self._open_ended else ''}"),
        ]
        for x, txt in labels:
            tw = fm.horizontalAdvance(txt)
            tx = x - tw / 2
            tx = max(rect.left() + 6, min(tx, rect.right() - tw - 6))
            p.drawText(QPointF(tx, baseline_y + 14), txt)


# ---------------------------------------------------------------------------
# Sound helper — non-blocking system sounds
# ---------------------------------------------------------------------------


_SOUND_DIR = Path("/System/Library/Sounds")
# Closest stock Windows sound for each macOS name.
_WINDOWS_SOUNDS = {
    "Tink": "ding.wav",
    "Pop": "ding.wav",
    "Ping": "notify.wav",
    "Glass": "chimes.wav",
    "Hero": "tada.wav",
}


def play_system_sound(name: str) -> None:
    """Play a system sound by its macOS name (e.g. 'Tink', 'Glass', 'Hero') asynchronously."""
    try:
        if sys.platform == "win32":
            import winsound

            path = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "Media" / _WINDOWS_SOUNDS[name]
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            return
        path = _SOUND_DIR / f"{name}.aiff"
        if not path.exists():
            return
        subprocess.Popen(
            ["afplay", str(path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        log.warning("Could not play sound %s", name, exc_info=True)


FILE_MANAGER = {"darwin": "Finder", "win32": "File Explorer"}.get(sys.platform, "your file manager")
TRASH = "Recycle Bin" if sys.platform == "win32" else "Trash"


def reveal_file(path: Path) -> None:
    """Show a file selected in Finder / File Explorer (elsewhere, just open its folder)."""
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(path)])
        elif sys.platform == "win32":
            # A string, not a list: Explorer needs the quotes around the path only,
            # and list quoting would wrap the whole "/select,..." argument.
            subprocess.Popen(f'explorer /select,"{path}"')
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))
    except Exception:
        log.warning("Could not reveal %s", path, exc_info=True)


STRAVA_UPLOAD_URL = "https://www.strava.com/upload/select"


def open_strava_upload(fit_path: Path | None) -> None:
    """Open Strava's upload page and reveal the FIT in the file manager, ready to drag in."""
    QDesktopServices.openUrl(QUrl(STRAVA_UPLOAD_URL))
    if fit_path is not None and fit_path.exists():
        reveal_file(fit_path)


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
