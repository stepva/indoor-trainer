"""Past rides view: history of finished rides from the results log."""

from __future__ import annotations

import logging
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QFile, QSize, Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..recording.results import ResultsLog, RideResult
from ..workout.library import match_workout
from ..workout.model import Workout
from . import theme
from .widgets import PowerSparkline, open_strava_upload

log = logging.getLogger(__name__)


class _RideRow(QFrame):
    def __init__(
        self,
        result: RideResult,
        fit_path: Path | None,
        on_summary: Callable[[RideResult], None] | None = None,
        on_delete: Callable[[RideResult], None] | None = None,
        workout: Workout | None = None,
        on_ride_again: Callable[[Workout], None] | None = None,
    ) -> None:
        super().__init__()
        self.setFrameShape(QFrame.NoFrame)
        self.setStyleSheet("background: transparent;")
        h = QHBoxLayout(self)
        h.setContentsMargins(8, 8, 8, 8)
        h.setSpacing(14)

        # Name + date column
        info_box = QWidget()
        info_box.setFixedWidth(250)  # fixed so the graphs line up from row to row
        info_box.setStyleSheet("background: transparent;")
        info = QVBoxLayout(info_box)
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(2)
        name = QLabel(result.workout_name)
        name.setToolTip(result.workout_name)
        name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)  # clip long names
        name.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 15px; font-weight: 600; background: transparent;"
        )
        when = QLabel(time.strftime("%a %d %b %Y · %H:%M", time.localtime(result.started_at_unix)))
        when.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 12px; background: transparent;")
        info.addWidget(name)
        info.addWidget(when)
        info.addStretch(1)
        h.addWidget(info_box)

        spark = PowerSparkline(result.power_trace)
        spark.setFixedSize(180, 44)
        h.addWidget(spark)

        # Stats line
        bits = [f"{result.duration_s // 60} min", f"{result.distance_m / 1000.0:.1f} km"]
        if result.avg_power_w is not None:
            bits.append(f"avg {result.avg_power_w} W")
        if result.avg_hr_bpm is not None:
            bits.append(f"HR {result.avg_hr_bpm}")
        if result.best_1min_w is not None:
            bits.append(f"best 1' {result.best_1min_w} W")
        stats = QLabel("   ·   ".join(bits))
        stats.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 13px; background: transparent;")
        h.addWidget(stats)
        h.addStretch(1)

        # FTP badge (ramp/FTP tests only)
        if result.ftp_estimate_w is not None:
            badge = QLabel(f"FTP {result.ftp_estimate_w} W")
            badge.setStyleSheet(
                f"color: {theme.ACCENT_TARGET}; font-size: 13px; font-weight: 700;"
                f"border: 1px solid {theme.ACCENT_TARGET}; border-radius: 9px;"
                "padding: 4px 10px; background: transparent;"
            )
            h.addWidget(badge)

        has_fit = fit_path is not None and fit_path.exists()
        self._open_summary = (lambda: on_summary(result)) if has_fit and on_summary else None
        if self._open_summary is not None:
            self.setCursor(Qt.PointingHandCursor)
            self.setToolTip("Open summary")
            summary = QPushButton("Summary")
            summary.setFocusPolicy(Qt.NoFocus)
            summary.clicked.connect(lambda *_: self._open_summary())
            h.addWidget(summary)

        actions = QPushButton("Actions")
        actions.setFocusPolicy(Qt.NoFocus)
        menu = QMenu(actions)
        menu.setStyleSheet(theme.MENU_QSS)
        if on_ride_again is not None:
            again = menu.addAction("Ride this workout again")
            again.setEnabled(workout is not None)
            if workout is not None:
                again.triggered.connect(lambda *_: on_ride_again(workout))
            else:
                again.setToolTip("This workout is no longer in your library")
            menu.addSeparator()
        png_path = fit_path.with_suffix(".png") if fit_path is not None else None
        reveal_img = menu.addAction("Reveal share image")
        reveal_img.setEnabled(png_path is not None and png_path.exists())
        reveal_img.triggered.connect(lambda *_: self._reveal(png_path))
        reveal = menu.addAction("Reveal FIT")
        reveal.setEnabled(has_fit)
        reveal.triggered.connect(lambda *_: self._reveal(fit_path))
        strava = menu.addAction("Upload to Strava")
        strava.setEnabled(has_fit)
        strava.setToolTip("Opens Strava's upload page and shows this ride's FIT in Finder")
        strava.triggered.connect(lambda *_: open_strava_upload(fit_path))
        menu.setToolTipsVisible(True)
        if on_delete is not None:
            menu.addSeparator()
            menu.addAction("Delete…").triggered.connect(lambda *_: on_delete(result))
        actions.setMenu(menu)
        h.addWidget(actions)

    def mouseReleaseEvent(self, ev) -> None:
        if ev.button() == Qt.LeftButton and self._open_summary is not None and self.rect().contains(ev.pos()):
            self._open_summary()
            return
        super().mouseReleaseEvent(ev)

    @staticmethod
    def _reveal(path: Path) -> None:
        try:
            subprocess.Popen(["open", "-R", str(path)])
        except Exception:
            pass


class RidesView(QWidget):
    def __init__(
        self,
        results_log: ResultsLog,
        rides_dir: Path,
        on_back: Callable[[], None],
        on_summary: Callable[[RideResult], None] | None = None,
        list_workouts: Callable[[], list[Workout]] | None = None,
        on_ride_again: Callable[[Workout], None] | None = None,
    ) -> None:
        super().__init__()
        self._list_workouts = list_workouts
        self._on_ride_again = on_ride_again
        self._log = results_log
        self._rides_dir = rides_dir
        self._on_summary = on_summary

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        header = QHBoxLayout()
        header.setSpacing(10)
        back = QPushButton("←")
        back.setFixedSize(40, 36)
        back.clicked.connect(on_back)
        header.addWidget(back)
        title = QLabel("Past rides")
        title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 24px; font-weight: 700; background: transparent;"
        )
        header.addWidget(title)
        self.count_label = QLabel("")
        self.count_label.setStyleSheet(
            f"color: {theme.TEXT_MUTED}; font-size: 13px; background: transparent;"
        )
        header.addWidget(self.count_label)
        header.addStretch(1)
        root.addLayout(header)

        self.list = QListWidget()
        self.list.setSpacing(6)
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.setSelectionMode(QListWidget.NoSelection)
        self.list.setFocusPolicy(Qt.NoFocus)
        self.list.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        root.addWidget(self.list, 1)

        self.empty_label = QLabel("No rides yet — finish a workout and it will show up here.")
        self.empty_label.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 14px;")
        self.empty_label.setAlignment(Qt.AlignCenter)
        root.addWidget(self.empty_label, 1)

        self.refresh()

    def refresh(self) -> None:
        self.list.clear()
        self._log.fill_missing_traces(self._rides_dir)
        results = self._log.load()
        self.count_label.setText(f"{len(results)} ride{'s' if len(results) != 1 else ''}")
        self.empty_label.setVisible(not results)
        self.list.setVisible(bool(results))
        workouts = self._list_workouts() if self._list_workouts else []
        for r in reversed(results):  # newest first
            it = QListWidgetItem(self.list)
            fit_path = self._rides_dir / r.fit_file if r.fit_file else None
            row = _RideRow(
                r,
                fit_path,
                on_summary=self._on_summary,
                on_delete=self._delete,
                workout=match_workout(workouts, r.workout_name),
                on_ride_again=self._on_ride_again,
            )
            it.setSizeHint(QSize(0, 72))
            self.list.addItem(it)
            self.list.setItemWidget(it, row)

    def _delete(self, result: RideResult) -> None:
        if delete_ride(self, self._rides_dir, self._log, result):
            self.refresh()


def delete_ride(parent: QWidget, rides_dir: Path, results_log: ResultsLog, result: RideResult) -> bool:
    """Confirm, then trash the ride's FIT + PNG and drop it from the log. Returns True if deleted."""
    when = time.strftime("%a %d %b %Y at %H:%M", time.localtime(result.started_at_unix))
    box = QMessageBox(parent)
    box.setWindowTitle("Delete ride?")
    box.setText(f"Delete \u201c{result.workout_name}\u201d from {when}?")
    box.setInformativeText("Its FIT file and share image will be moved to the Trash.")
    delete = box.addButton("Delete ride", QMessageBox.DestructiveRole)
    delete.setProperty("danger", True)
    cancel = box.addButton("Cancel", QMessageBox.RejectRole)
    box.setDefaultButton(cancel)
    box.exec()
    if box.clickedButton() is not delete:
        return False
    if result.fit_file:
        fit = rides_dir / result.fit_file
        # Trash rather than unlink so a mis-click is recoverable; the FIT must go too,
        # otherwise backfill would re-import the ride on next start.
        for p in (fit, fit.with_suffix(".png")):
            if p.exists() and not QFile.moveToTrash(str(p)):
                log.warning("Could not move %s to the Trash", p)
                if p.suffix == ".fit":
                    QMessageBox.warning(parent, "Delete failed", f"Could not move {p.name} to the Trash.")
                    return False
    results_log.remove(result)
    return True
