"""Library view: list workouts with a preview thumbnail and a Start button."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import date, datetime

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import settings, updates
from ..recording.results import ResultsLog, workout_history
from ..workout.library import WorkoutLibrary
from ..workout.model import Workout
from . import theme
from .widgets import ToggleSwitch, WorkoutBar, reveal_file


def _max_pct(w: Workout) -> float:
    vals = [
        v
        for s in w.steps
        if s.is_erg()
        for v in (s.target_pct, s.ramp_from_pct, s.ramp_to_pct)
        if v is not None
    ]
    return max(vals, default=0.0)


# key -> (label, default descending?). Never-done workouts always sort last for history keys.
SORTS: dict[str, tuple[str, bool]] = {
    "name": ("Name", False),
    "duration": ("Duration", False),
    "max_power": ("Max power", True),
    "last_done": ("Last done", True),
    "done_count": ("Times done", True),
    "created": ("Created", True),
}


def sort_workouts(
    workouts: list[Workout],
    history: dict[str, tuple[int, float]],
    key: str,
    reverse: bool = False,
    created: dict[str, float] | None = None,
) -> list[Workout]:
    """Sort for the library. `reverse` flips the key's natural direction."""
    by_name = sorted(workouts, key=lambda w: w.name.lower())
    if key == "name":
        return by_name[::-1] if reverse else by_name
    desc = SORTS[key][1] != reverse
    if key in ("last_done", "done_count"):
        idx = 1 if key == "last_done" else 0
        done = [w for w in by_name if w.name in history]
        never = [w for w in by_name if w.name not in history]
        done.sort(key=lambda w: history[w.name][idx], reverse=desc)
        return done + never
    if key == "created":
        value = lambda w: (created or {}).get(w.name, 0.0)  # noqa: E731
    else:
        value = (lambda w: w.total_duration_s) if key == "duration" else _max_pct
    return sorted(by_name, key=value, reverse=desc)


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
        h.setContentsMargins(8, 0, 8, 0)  # the list item already pads top and bottom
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
        meta.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 12px; background: transparent;")
        info.addWidget(name)
        info.addWidget(meta)
        if workout.description:
            desc = QLabel(workout.description)
            desc.setWordWrap(True)
            desc.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 12px; background: transparent;")
            info.addWidget(desc)
        if history is not None:
            done = QLabel(_history_text(history))
            done.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 12px; background: transparent;")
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


class _ExampleRow(QFrame):
    """Toggle + profile thumbnail + name; clicking anywhere on the row toggles it."""

    def __init__(self, workout: Workout) -> None:
        super().__init__()
        self.setStyleSheet("background: transparent;")
        self.setCursor(Qt.PointingHandCursor)
        h = QHBoxLayout(self)
        h.setContentsMargins(4, 4, 4, 4)
        h.setSpacing(12)
        self.box = ToggleSwitch()
        h.addWidget(self.box)
        thumb = WorkoutBar()
        thumb.setFixedSize(160, 48)
        thumb.set_workout(workout)
        thumb.setAttribute(Qt.WA_TransparentForMouseEvents)
        h.addWidget(thumb)
        info = QVBoxLayout()
        info.setSpacing(2)
        name = QLabel(workout.name)
        name.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 14px; font-weight: 600; background: transparent;"
        )
        mins = workout.total_duration_s // 60
        bits = [f"{mins} min", f"{len(workout.steps)} steps"]
        if workout.ftp_test:
            bits.append("FTP test")
        meta = QLabel("  ·  ".join(bits))
        meta.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 12px; background: transparent;")
        info.addStretch(1)
        info.addWidget(name)
        info.addWidget(meta)
        if workout.description:
            desc = QLabel(workout.description)
            desc.setWordWrap(True)
            desc.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 12px; background: transparent;")
            info.addWidget(desc)
        info.addStretch(1)
        h.addLayout(info, 1)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.box.toggle()
        super().mousePressEvent(event)


class ImportExamplesDialog(QDialog):
    """Pick which bundled example workouts to copy into the library."""

    def __init__(self, examples: list[Workout], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Workout templates")
        self.setMinimumSize(560, 520)
        self._examples = examples

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)
        intro = QLabel("Pick the workouts you'd like to add to your library.")
        intro.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 13px; background: transparent;")
        root.addWidget(intro)

        body = QWidget()
        col = QVBoxLayout(body)
        col.setSpacing(6)
        self._boxes: list[ToggleSwitch] = []
        for w in examples:
            row = _ExampleRow(w)
            row.box.toggled.connect(lambda *_: self._update_buttons())
            col.addWidget(row)
            self._boxes.append(row.box)
        col.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)

        buttons = QHBoxLayout()
        self.toggle_all_btn = QPushButton("Select all")
        self.toggle_all_btn.clicked.connect(self._toggle_all)
        buttons.addWidget(self.toggle_all_btn)
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.import_btn = QPushButton()
        self.import_btn.setProperty("primary", True)
        self.import_btn.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(self.import_btn)
        root.addLayout(buttons)
        self._update_buttons()

    def selected(self) -> list[Workout]:
        return [w for w, box in zip(self._examples, self._boxes) if box.isChecked()]

    def _toggle_all(self) -> None:
        check = not all(b.isChecked() for b in self._boxes)
        for b in self._boxes:
            b.setChecked(check)

    def _update_buttons(self) -> None:
        n = sum(b.isChecked() for b in self._boxes)
        all_on = bool(self._boxes) and n == len(self._boxes)
        self.toggle_all_btn.setText("Select none" if all_on else "Select all")
        self.import_btn.setText(f"Add {n} workout{'s' if n != 1 else ''}" if n else "Add workouts")
        self.import_btn.setEnabled(n > 0)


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
        root.addWidget(self._build_update_notice())

        self.search = QLineEdit()
        self.search.setPlaceholderText('Search workouts (name or step, e.g. "threshold", "vo2")')
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumHeight(36)
        self.search.textChanged.connect(lambda *_: self._apply_filter())
        sort_key, sort_rev = settings.get_library_sort()
        if sort_key not in SORTS:
            sort_key, sort_rev = "name", False
        self._sort_reversed = sort_rev
        self.sort_combo = QComboBox()
        self.sort_combo.setFocusPolicy(Qt.NoFocus)
        self.sort_combo.setMinimumHeight(36)
        for k, (label, _) in SORTS.items():
            self.sort_combo.addItem(f"Sort: {label}", k)
        self.sort_combo.setCurrentIndex(list(SORTS).index(sort_key))
        self.sort_combo.currentIndexChanged.connect(lambda *_: self._sort_changed(reset_dir=True))
        self.sort_dir_btn = QPushButton()
        self.sort_dir_btn.setFocusPolicy(Qt.NoFocus)
        self.sort_dir_btn.setFixedSize(40, 36)
        self.sort_dir_btn.setToolTip("Reverse the sort order")
        self.sort_dir_btn.clicked.connect(lambda *_: self._sort_changed(reset_dir=False))
        self._update_sort_dir_btn()
        search_row = QHBoxLayout()
        search_row.addWidget(self.search, 1)
        search_row.addWidget(self.sort_combo)
        search_row.addWidget(self.sort_dir_btn)
        root.addLayout(search_row)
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

        self.empty_state = QWidget()
        empty_col = QVBoxLayout(self.empty_state)
        empty_col.addStretch(1)
        empty_text = QLabel(
            "Your library is empty.\nStart with some ready-made workouts, or create your own with + New workout."
        )
        empty_text.setAlignment(Qt.AlignCenter)
        empty_text.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 15px; background: transparent;")
        empty_col.addWidget(empty_text)
        self.empty_import_btn = QPushButton("Browse workout templates")
        self.empty_import_btn.setProperty("primary", True)
        self.empty_import_btn.setMinimumHeight(38)
        self.empty_import_btn.clicked.connect(lambda *_: self._import_examples())
        empty_col.addWidget(self.empty_import_btn, 0, Qt.AlignHCenter)
        empty_col.addStretch(1)
        self.empty_state.hide()
        root.addWidget(self.empty_state, 1)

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
        self.dup_btn = dup_btn = QPushButton("Duplicate")
        dup_btn.clicked.connect(self._duplicate_selected)
        self.del_btn = del_btn = QPushButton("Delete")
        del_btn.setProperty("danger", True)
        del_btn.clicked.connect(self._delete_selected)
        self.list.itemSelectionChanged.connect(self._update_action_buttons)
        self.import_btn = QPushButton("Workout templates")
        self.import_btn.clicked.connect(lambda *_: self._import_examples())
        actions.addWidget(dup_btn)
        actions.addWidget(del_btn)
        actions.addWidget(self.import_btn)
        root.addLayout(actions)

        self.refresh()

    def _build_update_notice(self) -> QFrame:
        self.update_notice = QFrame()
        self.update_notice.setObjectName("card")
        row = QHBoxLayout(self.update_notice)
        row.setContentsMargins(16, 8, 8, 8)
        self.update_label = QLabel()
        self.update_label.setStyleSheet(f"color: {theme.TEXT}; font-size: 13px; background: transparent;")
        row.addWidget(self.update_label)
        row.addStretch(1)
        download = QPushButton("Download")
        download.setToolTip("Opens the download page in your browser")
        download.clicked.connect(lambda *_: QDesktopServices.openUrl(QUrl(updates.DOWNLOAD_PAGE_URL)))
        row.addWidget(download)
        self.update_dismiss_btn = QPushButton("Skip this version")
        self.update_dismiss_btn.clicked.connect(self._dismiss_update)
        row.addWidget(self.update_dismiss_btn)
        return self.update_notice

    def refresh_update_notice(self) -> None:
        version = updates.available()
        self.update_label.setText(f"Version {version} is available" if version else "")
        self.update_notice.setVisible(version is not None)

    def _dismiss_update(self) -> None:
        settings.set_dismissed_version(settings.get_latest_version())
        self.refresh_update_notice()

    def refresh(self) -> None:
        self.refresh_update_notice()
        self.list.clear()
        workouts = self._lib.list()
        history = {}
        if self._results_log is not None:
            history = workout_history(
                self._results_log.load(), {w.name: w.total_duration_s for w in workouts}
            )
        workouts = sort_workouts(
            workouts,
            history,
            self.sort_combo.currentData(),
            self._sort_reversed,
            created={w.name: self._lib.created_at(w) for w in workouts},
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
            it.setSizeHint(QSize(0, 122))  # fits a two-line description plus history
            self.list.addItem(it)
            self.list.setItemWidget(it, row)
        self._apply_filter()
        empty = not workouts
        self.list.setVisible(not empty)
        self.empty_state.setVisible(empty)
        has_examples = bool(self._lib.available_examples())
        self.import_btn.setEnabled(has_examples)
        self.import_btn.setToolTip(
            "Add ready-made workouts to your library"
            if has_examples
            else "You already have all the workout templates"
        )
        self.empty_import_btn.setVisible(has_examples)
        skipped = self._lib.skipped
        n = len(skipped)
        msg = f"Couldn't load {n} workout{'s' if n != 1 else ''}, please check the workout files"
        self.skipped_label.setText(
            f'<a href="#" style="color: {theme.DANGER_MUTED}; text-decoration: none;">{msg}</a>' if n else ""
        )
        self.skipped_label.setToolTip("\n".join(f"{name}: {why}" for name, why in skipped))
        self.skipped_label.setVisible(bool(n))

    def _sort_changed(self, *, reset_dir: bool) -> None:
        self._sort_reversed = False if reset_dir else not self._sort_reversed
        settings.set_library_sort(self.sort_combo.currentData(), self._sort_reversed)
        self._update_sort_dir_btn()
        self.refresh()

    def _update_sort_dir_btn(self) -> None:
        key = self.sort_combo.currentData()
        desc = SORTS[key][1] != self._sort_reversed
        self.sort_dir_btn.setText("↓" if desc else "↑")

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
        self._update_action_buttons()

    def _update_action_buttons(self) -> None:
        has = self._selected() is not None
        self.dup_btn.setEnabled(has)
        self.del_btn.setEnabled(has)

    def _reveal_skipped(self) -> None:
        """Show the first unloadable workout in the file manager."""
        target = self._lib.root
        if self._lib.skipped:
            target = self._lib.root / self._lib.skipped[0][0]
        reveal_file(target)

    def _selected(self) -> Workout | None:
        it = self.list.currentItem()
        if it is None or it.isHidden() or not it.isSelected():
            return None
        return it.data(Qt.UserRole)

    def _duplicate_selected(self) -> None:
        w = self._selected()
        if not w:
            return
        copy = Workout.from_dict(w.to_dict())
        copy.name = f"{w.name} (copy)"
        copy.created_at = time.time()
        self._lib.save(copy)
        self.refresh()

    def _delete_selected(self) -> None:
        w = self._selected()
        if not w:
            return
        self._lib.delete(w)
        self.refresh()

    def _import_examples(self) -> None:
        examples = self._lib.available_examples()
        if not examples:
            self.refresh()
            return
        dlg = ImportExamplesDialog(examples, self)
        if dlg.exec() == QDialog.Accepted and dlg.selected():
            self._lib.import_examples(dlg.selected())
        self.refresh()
