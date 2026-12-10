"""Library view: list workouts with a preview thumbnail and a Start button."""
from __future__ import annotations

import subprocess
from datetime import date, datetime
from typing import Callable

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..recording.results import ResultsLog, workout_history
from ..workout.library import WorkoutLibrary
from ..workout.model import Workout
from . import theme
from .widgets import WorkoutBar


def _history_text(history: tuple[int, float]) -> str:
    count, last_unix = history
    last = datetime.fromtimestamp(last_unix).date()
    days = (date.today() - last).days
    if days == 0:
        when = "today"
    elif days == 1:
        when = "yesterday"
    elif last.year == date.today().year:
        when = f"{last.day} {last:%b}"
    else:
        when = f"{last.day} {last:%b %Y}"
    return f"Done {count}×  ·  Last done {when}"


# ---------------------------------------------------------------------------
# Workout row (used as setItemWidget content)
# ---------------------------------------------------------------------------


class _WorkoutRow(QFrame):
    def __init__(
        self,
        workout: Workout,
        on_start: Callable[[Workout], None],
        on_edit: Callable[[Workout], None],
        history: tuple[int, float] | None = None,
    ) -> None:
        super().__init__()
        self.setFrameShape(QFrame.NoFrame)
        self.setStyleSheet("background: transparent;")
        h = QHBoxLayout(self)
        h.setContentsMargins(8, 8, 8, 8)
        h.setSpacing(14)

        # Thumbnail preview of the workout shape
        thumb = WorkoutBar()
        thumb.setFixedSize(280, 84)
        thumb.set_workout(workout)
        h.addWidget(thumb)

        # Text column
        info = QVBoxLayout()
        info.setSpacing(2)
        name = QLabel(workout.name)
        name.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 16px; font-weight: 600; background: transparent;"
        )
        mins = workout.total_duration_s // 60
        secs = workout.total_duration_s % 60
        meta_bits = [f"{mins} min" + (f" {secs}s" if secs else ""), f"{len(workout.steps)} steps"]
        if workout.ftp_test:
            meta_bits.append("FTP test")
        meta = QLabel("  ·  ".join(meta_bits))
        meta.setStyleSheet(
            f"color: {theme.TEXT_MUTED}; font-size: 12px; background: transparent;"
        )
        info.addWidget(name)
        info.addWidget(meta)
        if history is not None:
            done = QLabel(_history_text(history))
            done.setStyleSheet(
                f"color: {theme.TEXT_MUTED}; font-size: 12px; background: transparent;"
            )
            info.addWidget(done)
        info.addStretch(1)
        h.addLayout(info, 1)

        # Buttons
        edit = QPushButton("Edit")
        edit.clicked.connect(lambda *_: on_edit(workout))
        start = QPushButton("Start  ▶")
        start.setProperty("primary", True)
        start.setMinimumWidth(110)
        start.setMinimumHeight(38)
        start.clicked.connect(lambda *_: on_start(workout))
        h.addWidget(edit)
        h.addWidget(start)


# ---------------------------------------------------------------------------
# Library view
# ---------------------------------------------------------------------------


class LibraryView(QWidget):
    def __init__(
        self,
        library: WorkoutLibrary,
        on_start: Callable[[Workout], None],
        on_edit: Callable[[Workout | None], None],
        on_rides: Callable[[], None] | None = None,
        on_settings: Callable[[], None] | None = None,
        results_log: ResultsLog | None = None,
    ) -> None:
        super().__init__()
        self._lib = library
        self._results_log = results_log
        self._on_start = on_start
        self._on_edit = on_edit
        self._on_rides = on_rides

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        # Header
        header = QHBoxLayout()
        title = QLabel("Workouts")
        title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 24px; font-weight: 700; background: transparent;"
        )
        header.addWidget(title)
        header.addStretch(1)
        reload_btn = QPushButton("↻ Reload")
        reload_btn.setMinimumHeight(36)
        reload_btn.setToolTip("Re-read the workouts folder")
        reload_btn.clicked.connect(lambda *_: self.refresh())
        header.addWidget(reload_btn)
        if self._on_rides is not None:
            rides_btn = QPushButton("Past rides")
            rides_btn.setMinimumHeight(36)
            rides_btn.clicked.connect(lambda *_: self._on_rides())
            header.addWidget(rides_btn)
        if on_settings is not None:
            settings_btn = QPushButton("Settings")
            settings_btn.setMinimumHeight(36)
            settings_btn.clicked.connect(lambda *_: on_settings())
            header.addWidget(settings_btn)
        new_btn = QPushButton("+ New workout")
        new_btn.setProperty("primary", True)
        new_btn.setMinimumHeight(36)
        new_btn.clicked.connect(lambda *_: self._on_edit(None))
        header.addWidget(new_btn)
        root.addLayout(header)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search workouts (name or step, e.g. \"threshold\", \"vo2\")")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumHeight(36)
        self.search.textChanged.connect(lambda *_: self._apply_filter())
        root.addWidget(self.search)
        QShortcut(QKeySequence.Find, self, activated=self._focus_search)
        QShortcut(QKeySequence(Qt.Key_Escape), self.search, activated=self.search.clear)

        self.no_match_label = QLabel("No workouts match your search")
        self.no_match_label.setAlignment(Qt.AlignCenter)
        self.no_match_label.setStyleSheet(
            f"color: {theme.TEXT_MUTED}; font-size: 14px; background: transparent;"
        )
        self.no_match_label.hide()

        # List
        self.list = QListWidget()
        self.list.setSpacing(8)
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.setSelectionMode(QListWidget.SingleSelection)
        self.list.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        root.addWidget(self.list, 1)
        root.addWidget(self.no_match_label)

        # Bottom action row (delete / duplicate)
        actions = QHBoxLayout()
        self.skipped_label = QLabel("")
        self.skipped_label.setStyleSheet(
            f"color: {theme.DANGER_MUTED}; font-size: 12px; background: transparent;"
        )
        self.skipped_label.setCursor(Qt.PointingHandCursor)
        self.skipped_label.linkActivated.connect(lambda *_: self._reveal_skipped())
        actions.addWidget(self.skipped_label, 0, Qt.AlignVCenter)
        actions.addStretch(1)
        dup_btn = QPushButton("Duplicate")
        dup_btn.clicked.connect(self._duplicate_selected)
        del_btn = QPushButton("Delete")
        del_btn.setProperty("danger", True)
        del_btn.clicked.connect(self._delete_selected)
        actions.addWidget(dup_btn)
        actions.addWidget(del_btn)
        root.addLayout(actions)

        self.refresh()

    def refresh(self) -> None:
        self.list.clear()
        workouts = self._lib.list()
        history = {}
        if self._results_log is not None:
            history = workout_history(
                self._results_log.load(), {w.name: w.total_duration_s for w in workouts}
            )
        for w in workouts:
            it = QListWidgetItem(self.list)
            it.setData(Qt.UserRole, w)
            row = _WorkoutRow(
                w,
                on_start=self._on_start,
                on_edit=self._on_edit,
                history=history.get(w.name),
            )
            it.setSizeHint(QSize(0, 110))
            self.list.addItem(it)
            self.list.setItemWidget(it, row)
        self._apply_filter()
        skipped = self._lib.skipped
        n = len(skipped)
        msg = f"Couldn't load {n} workout{'s' if n != 1 else ''}, please check the workout files"
        self.skipped_label.setText(
            f'<a href="#" style="color: {theme.DANGER_MUTED}; text-decoration: none;">{msg}</a>'
            if n
            else ""
        )
        self.skipped_label.setToolTip("\n".join(f"{name}: {why}" for name, why in skipped))
        self.skipped_label.setVisible(bool(n))

    def _focus_search(self) -> None:
        self.search.setFocus()
        self.search.selectAll()

    def _apply_filter(self) -> None:
        """Hide rows unless every search word appears in the name or a step label."""
        terms = self.search.text().lower().split()
        shown = 0
        for i in range(self.list.count()):
            it = self.list.item(i)
            w: Workout = it.data(Qt.UserRole)
            haystack = " ".join([w.name, *(s.label for s in w.steps)]).lower()
            match = all(t in haystack for t in terms)
            it.setHidden(not match)
            shown += match
        current = self.list.currentItem()
        if current is not None and current.isHidden():
            # Don't let Delete/Duplicate act on a workout the user can't see.
            self.list.setCurrentRow(-1)
        self.no_match_label.setVisible(bool(terms) and shown == 0 and self.list.count() > 0)

    def _reveal_skipped(self) -> None:
        """Show the first unloadable workout selected in Finder."""
        target = self._lib.root
        if self._lib.skipped:
            target = self._lib.root / self._lib.skipped[0][0]
        try:
            subprocess.Popen(["open", "-R", str(target)])
        except Exception:  # noqa: BLE001
            pass

    def _selected(self) -> Workout | None:
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def _duplicate_selected(self) -> None:
        w = self._selected()
        if not w:
            return
        copy = Workout.from_dict(w.to_dict())
        copy.name = f"{w.name} (copy)"
        self._lib.save(copy)
        self.refresh()

    def _delete_selected(self) -> None:
        w = self._selected()
        if not w:
            return
        self._lib.delete(w)
        self.refresh()
