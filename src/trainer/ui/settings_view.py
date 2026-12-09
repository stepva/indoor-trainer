"""Settings view: choose where rides are stored."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .. import settings
from ..settings import DEFAULT_RIDES_DIR
from . import theme


class SettingsView(QWidget):
    def __init__(
        self,
        rides_dir: Path,
        on_back: Callable[[], None],
        on_rides_dir_changed: Callable[[Path | None], None],
    ) -> None:
        super().__init__()
        self._on_changed = on_rides_dir_changed

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        header = QHBoxLayout()
        header.setSpacing(10)
        back = QPushButton("←")
        back.setFixedSize(40, 36)
        back.clicked.connect(on_back)
        header.addWidget(back)
        title = QLabel("Settings")
        title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 24px; font-weight: 700; background: transparent;"
        )
        header.addWidget(title)
        header.addStretch(1)
        root.addLayout(header)

        ftp_heading = QLabel("FTP")
        ftp_heading.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 16px; font-weight: 600; background: transparent;"
        )
        root.addWidget(ftp_heading)
        ftp_hint = QLabel(
            "Used for zone colours and TSS/IF. Rides record the FTP they were done at. "
            "Workouts marked as an FTP test offer to update this when they finish."
        )
        ftp_hint.setWordWrap(True)
        ftp_hint.setStyleSheet(
            f"color: {theme.TEXT_MUTED}; font-size: 12px; background: transparent;"
        )
        root.addWidget(ftp_hint)
        ftp_row = QHBoxLayout()
        self.ftp_spin = QSpinBox()
        self.ftp_spin.setRange(50, 600)
        self.ftp_spin.setSuffix(" W")
        self.ftp_spin.setMinimumHeight(34)
        self.ftp_spin.setValue(settings.get_ftp())
        self.ftp_spin.valueChanged.connect(settings.set_ftp)
        ftp_row.addWidget(self.ftp_spin)
        ftp_row.addStretch(1)
        root.addLayout(ftp_row)

        hr_heading = QLabel("Heart rate")
        hr_heading.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 16px; font-weight: 600; background: transparent;"
        )
        root.addWidget(hr_heading)
        self.show_hr_check = QCheckBox("Show heart rate (connect button and tile)")
        self.show_hr_check.setChecked(settings.get_show_hr())
        self.show_hr_check.toggled.connect(settings.set_show_hr)
        root.addWidget(self.show_hr_check)
        hr_hint = QLabel("Turn off if you ride without a heart rate monitor.")
        hr_hint.setStyleSheet(
            f"color: {theme.TEXT_MUTED}; font-size: 12px; background: transparent;"
        )
        root.addWidget(hr_hint)

        heading = QLabel("Rides folder")
        heading.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 16px; font-weight: 600; background: transparent;"
        )
        root.addWidget(heading)
        hint = QLabel(
            "FIT files, share images and the ride history are saved here. "
            "Existing rides are not moved when you change this."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(
            f"color: {theme.TEXT_MUTED}; font-size: 12px; background: transparent;"
        )
        root.addWidget(hint)

        row = QHBoxLayout()
        self.path_label = QLabel()
        self.path_label.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 13px; background: transparent;"
        )
        self.path_label.setWordWrap(True)
        row.addWidget(self.path_label, 1)
        choose = QPushButton("Choose…")
        choose.clicked.connect(self._choose)
        row.addWidget(choose)
        self.reset_btn = QPushButton("Reset to default")
        self.reset_btn.clicked.connect(lambda *_: self._on_changed(None))
        row.addWidget(self.reset_btn)
        root.addLayout(row)

        trainer_heading = QLabel("Trainer")
        trainer_heading.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 16px; font-weight: 600; background: transparent;"
        )
        root.addWidget(trainer_heading)
        trainer_hint = QLabel(
            "The last trainer you connected to is remembered. When it is found "
            "during a scan, Connect trainer joins it without asking."
        )
        trainer_hint.setWordWrap(True)
        trainer_hint.setStyleSheet(
            f"color: {theme.TEXT_MUTED}; font-size: 12px; background: transparent;"
        )
        root.addWidget(trainer_hint)
        trainer_row = QHBoxLayout()
        self.trainer_label = QLabel()
        self.trainer_label.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 13px; background: transparent;"
        )
        trainer_row.addWidget(self.trainer_label, 1)
        self.forget_btn = QPushButton("Forget")
        self.forget_btn.clicked.connect(self._forget_trainer)
        trainer_row.addWidget(self.forget_btn)
        root.addLayout(trainer_row)
        root.addStretch(1)

        reset_row = QHBoxLayout()
        reset_row.addStretch(1)
        self.reset_all_btn = QPushButton("Reset all settings")
        self.reset_all_btn.setProperty("danger", True)
        self.reset_all_btn.clicked.connect(self._reset_all)
        reset_row.addWidget(self.reset_all_btn)
        root.addLayout(reset_row)

        self.set_rides_dir(rides_dir)
        self._refresh_trainer()

    def showEvent(self, event) -> None:  # noqa: N802
        self._refresh_trainer()
        super().showEvent(event)

    def _refresh_trainer(self) -> None:
        saved = settings.get_trainer()
        if saved:
            address, name = saved
            self.trainer_label.setText(name or address)
        else:
            self.trainer_label.setText("None remembered")
        self.forget_btn.setEnabled(saved is not None)

    def _forget_trainer(self) -> None:
        settings.clear_trainer()
        self._refresh_trainer()

    def _reset_all(self) -> None:
        answer = QMessageBox.question(
            self,
            "Reset all settings",
            "Reset all settings to their defaults?\n\nExisting rides are not deleted or moved.",
            QMessageBox.Reset | QMessageBox.Cancel,
            QMessageBox.Cancel,
        )
        if answer != QMessageBox.Reset:
            return
        if settings.get_rides_dir() != DEFAULT_RIDES_DIR:
            self._on_changed(None)
        self.ftp_spin.blockSignals(True)
        self.ftp_spin.setValue(settings.DEFAULT_FTP_W)
        self.ftp_spin.blockSignals(False)
        self.show_hr_check.blockSignals(True)
        self.show_hr_check.setChecked(True)
        self.show_hr_check.blockSignals(False)
        settings.reset_all()
        self._refresh_trainer()

    def set_ftp(self, watts: int) -> None:
        self.ftp_spin.setValue(watts)

    def set_rides_dir(self, path: Path) -> None:
        self.path_label.setText(str(path))
        self.reset_btn.setEnabled(path != DEFAULT_RIDES_DIR)

    def _choose(self) -> None:
        start = self.path_label.text()
        chosen = QFileDialog.getExistingDirectory(self, "Choose rides folder", start)
        if chosen:
            self._on_changed(Path(chosen))
