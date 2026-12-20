"""Workout builder: live preview, named blocks, and a step table."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import settings
from ..workout.model import Step, Workout
from . import theme
from .widgets import ToggleSwitch, WorkoutBar

KINDS = ["steady", "ramp", "free"]


def _fmt_pct(v: float | None) -> str:
    if v is None:
        return ""
    return str(int(v)) if float(v).is_integer() else f"{v:g}"


def _section_label(text: str) -> QLabel:
    lbl = QLabel(text.upper())
    lbl.setStyleSheet(
        f"color: {theme.TEXT_DIM}; font-size: 11px; font-weight: 600; "
        f"letter-spacing: 1.4px; background: transparent;"
    )
    return lbl


class WorkoutBuilderView(QWidget):
    """Edit a workout. Calls `on_save(new, old_name)` when Save is clicked."""

    def __init__(
        self,
        workout: Workout,
        on_save: Callable[[Workout, str], None],
        on_cancel: Callable[[], None],
    ) -> None:
        super().__init__()
        self._original_name = workout.name
        self._created_at = workout.created_at
        self._on_save = on_save
        self._on_cancel = on_cancel

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 18)
        root.setSpacing(14)

        # Header bar
        header = QHBoxLayout()
        back = QPushButton("←")
        back.setFixedSize(40, 36)
        back.clicked.connect(self._on_cancel)
        header.addWidget(back)
        title = QLabel("Edit workout")
        title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 22px; font-weight: 700; background: transparent;"
        )
        header.addWidget(title)
        header.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self._on_cancel)
        save_btn = QPushButton("Save")
        save_btn.setProperty("primary", True)
        save_btn.setMinimumHeight(36)
        save_btn.setMinimumWidth(110)
        save_btn.clicked.connect(self._save)
        header.addWidget(cancel_btn)
        header.addWidget(save_btn)
        root.addLayout(header)

        # Name + FTP card
        name_card = QFrame()
        name_card.setObjectName("card")
        nh = QHBoxLayout(name_card)
        nh.setContentsMargins(18, 14, 18, 14)
        nh.setSpacing(20)
        nbl = QVBoxLayout()
        nbl.setSpacing(4)
        nbl.addWidget(_section_label("Name"))
        self.name_edit = QLineEdit(workout.name)
        self.name_edit.setMinimumHeight(34)
        nbl.addWidget(self.name_edit)
        nbl.addWidget(_section_label("Description"))
        self.description_edit = QLineEdit(workout.description)
        self.description_edit.setPlaceholderText("Optional: what it's for, who it suits")
        self.description_edit.setMinimumHeight(34)
        nbl.addWidget(self.description_edit)
        nh.addLayout(nbl, 3)
        self.ftp_test_check = ToggleSwitch("FTP test")
        self.ftp_test_check.setToolTip("After this workout, offer to update your FTP from the best 1 minute")
        self.ftp_test_check.setChecked(workout.ftp_test)
        nh.addWidget(self.ftp_test_check, 0, Qt.AlignBottom)
        root.addWidget(name_card)

        # Live workout preview
        preview_label = _section_label("Profile")
        root.addWidget(preview_label)
        self.preview = WorkoutBar()
        root.addWidget(self.preview)
        self.total_label = QLabel("")
        self.total_label.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 12px; background: transparent;")
        root.addWidget(self.total_label)

        # Steps table
        root.addWidget(_section_label("Steps"))
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Kind", "Duration (s)", "% FTP", "Ramp from %", "Ramp to %", "Label"]
        )
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        root.addWidget(self.table, 1)

        # Step buttons
        sb = QHBoxLayout()
        self._row_btns: dict[str, QPushButton] = {}
        for label, fn, primary in [
            ("+ Add step", self._add_step, True),
            ("Duplicate step", self._dup_step, False),
            ("Delete step", self._del_step, False),
            ("↑ Move up", lambda: self._move(-1), False),
            ("↓ Move down", lambda: self._move(1), False),
        ]:
            b = QPushButton(label)
            if primary:
                b.setProperty("primary", True)
            b.clicked.connect(fn)
            sb.addWidget(b)
            if not primary:
                self._row_btns[label] = b
        sb.addStretch(1)
        root.addLayout(sb)

        # Populate
        for s in workout.steps:
            self._insert_row(s, refresh=False)
        self._refresh_preview()
        self.table.itemChanged.connect(lambda *_: self._refresh_preview())
        self.table.itemSelectionChanged.connect(self._update_step_buttons)
        self._update_step_buttons()

    def _selected_row(self) -> int:
        """The current row, but only while a row is actually selected."""
        if not self.table.selectionModel().hasSelection():
            return -1
        return self.table.currentRow()

    def _update_step_buttons(self) -> None:
        r = self._selected_row()
        self._row_btns["Duplicate step"].setEnabled(r >= 0)
        self._row_btns["Delete step"].setEnabled(r >= 0)
        self._row_btns["↑ Move up"].setEnabled(r > 0)
        self._row_btns["↓ Move down"].setEnabled(0 <= r < self.table.rowCount() - 1)

    # ---- table helpers --------------------------------------------------

    def _insert_row(self, s: Step, *, refresh: bool = True) -> None:
        r = self.table.rowCount()
        self.table.insertRow(r)
        kind = QComboBox()
        kind.addItems(KINDS)
        kind.setCurrentText(s.kind)
        kind.currentTextChanged.connect(lambda *_: self._refresh_preview())
        self.table.setCellWidget(r, 0, kind)
        for col, val in [
            (1, str(s.duration_s)),
            (2, _fmt_pct(s.target_pct)),
            (3, _fmt_pct(s.ramp_from_pct)),
            (4, _fmt_pct(s.ramp_to_pct)),
            (5, s.label),
        ]:
            it = QTableWidgetItem(val)
            it.setTextAlignment(Qt.AlignVCenter | (Qt.AlignLeft if col == 5 else Qt.AlignRight))
            self.table.setItem(r, col, it)
        if refresh:
            self._refresh_preview()

    def _row_to_step(self, r: int) -> Step:
        kind_w = self.table.cellWidget(r, 0)
        assert isinstance(kind_w, QComboBox)
        kind = kind_w.currentText()

        def _int(c: int) -> int | None:
            it = self.table.item(r, c)
            if not it or not it.text().strip():
                return None
            try:
                return int(it.text().strip())
            except ValueError:
                return None

        def _pct(c: int) -> float | None:
            it = self.table.item(r, c)
            if not it or not it.text().strip():
                return None
            try:
                v = float(it.text().strip().rstrip("%"))
            except ValueError:
                return None
            return int(v) if v.is_integer() else v

        return Step(
            kind=kind,  # type: ignore[arg-type]
            duration_s=_int(1) or 60,
            target_pct=_pct(2),
            ramp_from_pct=_pct(3),
            ramp_to_pct=_pct(4),
            label=(self.table.item(r, 5).text() if self.table.item(r, 5) else ""),
        )

    def _add_step(self) -> None:
        self._insert_row(Step(kind="steady", duration_s=60, target_pct=60, label=""))

    def _dup_step(self) -> None:
        r = self._selected_row()
        if r < 0:
            return
        self._insert_row(self._row_to_step(r))

    def _del_step(self) -> None:
        r = self._selected_row()
        if r >= 0:
            self.table.removeRow(r)
            self._refresh_preview()
            self._update_step_buttons()

    def _move(self, delta: int) -> None:
        r = self._selected_row()
        new_r = r + delta
        if r < 0 or not (0 <= new_r < self.table.rowCount()):
            return
        steps = [self._row_to_step(i) for i in range(self.table.rowCount())]
        steps[r], steps[new_r] = steps[new_r], steps[r]
        self.table.setRowCount(0)
        for s in steps:
            self._insert_row(s, refresh=False)
        self.table.selectRow(new_r)
        self._refresh_preview()
        self._update_step_buttons()

    def _current_workout(self) -> Workout:
        steps = [self._row_to_step(i) for i in range(self.table.rowCount())]
        return Workout(
            name=self.name_edit.text().strip() or "Untitled",
            ftp_test=self.ftp_test_check.isChecked(),
            steps=steps,
            created_at=self._created_at,
            description=self.description_edit.text().strip(),
        )

    def _refresh_preview(self) -> None:
        wk = self._current_workout()
        ftp = settings.get_ftp()
        self.preview.set_workout(wk, ftp=ftp)
        secs = wk.total_duration_s
        n = len(wk.steps)
        self.total_label.setText(
            f"Total: {secs // 60} min {secs % 60:02d} s  ·  {n} steps  ·  targets are % of FTP ({ftp} W)"
        )
        self.table.blockSignals(True)
        for r, step in enumerate(wk.steps):
            for col, pct in ((2, step.target_pct), (3, step.ramp_from_pct), (4, step.ramp_to_pct)):
                it = self.table.item(r, col)
                if it is not None:
                    it.setToolTip("" if pct is None else f"{round(pct * ftp / 100)} W at FTP {ftp} W")
        self.table.blockSignals(False)

    def _save(self) -> None:
        self._on_save(self._current_workout(), self._original_name)
