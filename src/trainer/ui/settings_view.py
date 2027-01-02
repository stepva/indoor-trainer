"""Settings view: grouped cards of preferences."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, __version__, physics, settings, updates
from ..settings import DEFAULT_RIDES_DIR, DEFAULT_WORKOUTS_DIR
from ..updates import is_release
from . import theme
from .widgets import ToggleSwitch, reveal_file


def _title_label(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet(f"color: {theme.TEXT}; font-size: 14px; font-weight: 600; background: transparent;")
    return lbl


def _hint_label(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setWordWrap(True)
    lbl.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 12px; background: transparent;")
    return lbl


def _group_title(text: str) -> QLabel:
    lbl = QLabel(text.upper())
    lbl.setStyleSheet(
        f"color: {theme.TEXT_DIM}; font-size: 11px; font-weight: 700;"
        " letter-spacing: 1px; background: transparent; padding: 0 4px;"
    )
    return lbl


class _Card(QFrame):
    """Rounded group of setting rows separated by hairlines."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("card")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self._rows = 0

    def add_row(self, title: str, hint: QLabel | str, *controls: QWidget) -> QLabel:
        if self._rows:
            line = QFrame()
            line.setFixedHeight(1)
            line.setStyleSheet(f"background: {theme.BORDER}; border: none;")
            self._layout.addWidget(line)
        self._rows += 1
        hint_lbl = _hint_label(hint) if isinstance(hint, str) else hint
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        h = QHBoxLayout(row)
        h.setContentsMargins(18, 14, 18, 14)
        h.setSpacing(16)
        text = QVBoxLayout()
        text.setSpacing(3)
        text.addWidget(_title_label(title))
        text.addWidget(hint_lbl)
        h.addLayout(text, 1)
        for c in controls:
            h.addWidget(c, 0, Qt.AlignVCenter)
        self._layout.addWidget(row)
        return hint_lbl


class SettingsView(QWidget):
    def __init__(
        self,
        rides_dir: Path,
        workouts_dir: Path,
        on_rides_dir_changed: Callable[[Path | None], None],
        on_workouts_dir_changed: Callable[[Path | None], None],
        on_update_found: Callable[[], None],
    ) -> None:
        super().__init__()
        self._on_changed = on_rides_dir_changed
        self._on_workouts_changed = on_workouts_dir_changed
        self._on_update_found = on_update_found
        self._checker = updates.UpdateChecker(self._checked, parent=self, on_failed=self._check_failed)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 0)
        outer.setSpacing(14)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        outer.addWidget(scroll, 1)

        page = QWidget()
        page.setStyleSheet("background: transparent;")
        scroll.setWidget(page)
        page_row = QHBoxLayout(page)
        page_row.setContentsMargins(0, 0, 0, 0)
        column = QWidget()
        column.setMaximumWidth(720)
        column.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        page_row.addStretch(1)
        page_row.addWidget(column, 100, Qt.AlignTop)
        page_row.addStretch(1)
        root = QVBoxLayout(column)
        root.setContentsMargins(0, 4, 0, 24)
        root.setSpacing(8)

        # Training
        root.addWidget(_group_title("Training"))
        training = _Card()
        self.ftp_spin = QSpinBox()
        self.ftp_spin.setRange(50, 600)
        self.ftp_spin.setSuffix(" W")
        self.ftp_spin.setMinimumHeight(34)
        self.ftp_spin.setMinimumWidth(110)
        self.ftp_spin.setValue(settings.get_ftp())
        self.ftp_spin.valueChanged.connect(settings.set_ftp)
        training.add_row(
            "FTP",
            "Used for zone colours, IF and TSS. FTP-test workouts offer to update it.",
            self.ftp_spin,
        )
        self.cadence_spin = QSpinBox()
        self.cadence_spin.setRange(50, 130)
        self.cadence_spin.setSuffix(" rpm")
        self.cadence_spin.setMinimumHeight(34)
        self.cadence_spin.setMinimumWidth(110)
        self.cadence_spin.setValue(settings.get_preferred_cadence())
        self.cadence_spin.valueChanged.connect(settings.set_preferred_cadence)
        training.add_row(
            "Preferred cadence",
            "Shown as the target line on the ride screen's cadence graph.",
            self.cadence_spin,
        )
        self.countdown_spin = QSpinBox()
        self.countdown_spin.setRange(0, 60)
        self.countdown_spin.setSuffix(" s")
        self.countdown_spin.setSpecialValueText("Off")
        self.countdown_spin.setMinimumHeight(34)
        self.countdown_spin.setMinimumWidth(110)
        self.countdown_spin.setValue(settings.get_countdown_s())
        self.countdown_spin.valueChanged.connect(settings.set_countdown_s)
        training.add_row(
            "Start countdown",
            "Time to get on the bike after pressing Start. Off starts straight away.",
            self.countdown_spin,
        )
        self.show_hr_check = ToggleSwitch()
        self.show_hr_check.setChecked(settings.get_show_hr())
        self.show_hr_check.toggled.connect(settings.set_show_hr)
        training.add_row(
            "Show heart rate",
            "Turn off if you ride without a heart rate monitor.",
            self.show_hr_check,
        )
        root.addWidget(training)
        root.addSpacing(16)

        # Devices
        root.addWidget(_group_title("Devices"))
        devices = _Card()
        self.auto_connect_check = ToggleSwitch()
        self.auto_connect_check.setChecked(settings.get_auto_connect())
        self.auto_connect_check.toggled.connect(settings.set_auto_connect)
        devices.add_row(
            "Auto-connect",
            "Connect to the remembered devices when you open a workout. "
            "Nothing pops up if they aren't found.",
            self.auto_connect_check,
        )
        self.forget_btn = QPushButton("Forget")
        self.forget_btn.clicked.connect(self._forget_trainer)
        self.trainer_label = devices.add_row("Remembered trainer", "", self.forget_btn)
        self.forget_hr_btn = QPushButton("Forget")
        self.forget_hr_btn.clicked.connect(self._forget_hr)
        self.hr_device_label = devices.add_row("Remembered heart rate sensor", "", self.forget_hr_btn)
        root.addWidget(devices)
        root.addSpacing(16)

        # Storage
        root.addWidget(_group_title("Storage"))
        storage = _Card()
        choose = QPushButton("Choose")
        choose.clicked.connect(self._choose)
        self.reset_btn = QPushButton("Reset")
        self.reset_btn.setToolTip("Go back to the default rides folder")
        self.reset_btn.clicked.connect(lambda *_: self._on_changed(None))
        self.path_label = storage.add_row("Rides folder", "", choose, self.reset_btn)
        self.path_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        choose_workouts = QPushButton("Choose")
        choose_workouts.clicked.connect(self._choose_workouts)
        self.workouts_reset_btn = QPushButton("Reset")
        self.workouts_reset_btn.setToolTip("Go back to the default workouts folder")
        self.workouts_reset_btn.clicked.connect(lambda *_: self._on_workouts_changed(None))
        self.workouts_path_label = storage.add_row(
            "Workouts folder", "", choose_workouts, self.workouts_reset_btn
        )
        self.workouts_path_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        show_log = QPushButton("Show")
        show_log.setToolTip("Reveal the log file, e.g. to send it along with a bug report")
        show_log.clicked.connect(self._show_log)
        log_label = storage.add_row("Log file", str(settings.log_dir() / settings.LOG_FILE_NAME), show_log)
        log_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        root.addWidget(storage)
        root.addSpacing(16)

        # Updates
        root.addWidget(_group_title("Updates"))
        updates_card = _Card()
        self.check_updates_check = ToggleSwitch()
        self.check_updates_check.setChecked(settings.get_check_updates())
        self.check_updates_check.toggled.connect(settings.set_check_updates)
        updates_card.add_row(
            "Check for updates",
            "Asks GitHub once a day, when the app starts, if there's a newer version. No ride data is sent.",
            self.check_updates_check,
        )
        self.check_now_btn = QPushButton("Check now")
        self.check_now_btn.setEnabled(is_release())
        self.check_now_btn.clicked.connect(self._check_now)
        self.check_now_label = updates_card.add_row(
            "Installed version",
            __version__ if is_release() else "Running from source, so there's nothing to update.",
            self.check_now_btn,
        )
        root.addWidget(updates_card)
        root.addSpacing(16)

        # Advanced
        root.addWidget(_group_title("Advanced"))
        advanced = _Card()
        self._physics_spins: list[tuple[QDoubleSpinBox, float]] = []
        for title_text, hint_text, lo, hi, step, decimals, suffix, default, get, put in (
            (
                "Rider + bike mass",
                "Total weight, used to estimate speed from power.",
                30.0,
                250.0,
                0.5,
                1,
                " kg",
                physics.DEFAULT_MASS_KG,
                settings.get_mass_kg,
                settings.set_mass_kg,
            ),
            (
                "Drag area (CdA)",
                "Lower is more aerodynamic. Hoods is about 0.30.",
                0.10,
                0.80,
                0.01,
                3,
                " m²",
                physics.DEFAULT_CDA,
                settings.get_cda,
                settings.set_cda,
            ),
            (
                "Rolling resistance (Crr)",
                "Tyre and road friction. Smooth tarmac is about 0.005.",
                0.001,
                0.030,
                0.0005,
                4,
                "",
                physics.DEFAULT_CRR,
                settings.get_crr,
                settings.set_crr,
            ),
        ):
            spin = QDoubleSpinBox()
            spin.setRange(lo, hi)
            spin.setSingleStep(step)
            spin.setDecimals(decimals)
            spin.setSuffix(suffix)
            spin.setMinimumHeight(34)
            spin.setMinimumWidth(110)
            spin.setValue(get())
            spin.valueChanged.connect(put)
            advanced.add_row(title_text, hint_text, spin)
            self._physics_spins.append((spin, default))
        root.addWidget(advanced)
        advanced_hint = _hint_label(
            "Affects the speed and distance estimate from your next ride. Power and "
            "heart rate are always real measurements."
        )
        advanced_hint.setContentsMargins(4, 0, 4, 0)
        root.addWidget(advanced_hint)
        root.addSpacing(16)

        # Reset
        root.addWidget(_group_title("Reset"))
        danger = _Card()
        self.reset_all_btn = QPushButton("Reset all settings")
        self.reset_all_btn.setProperty("danger", True)
        self.reset_all_btn.clicked.connect(self._reset_all)
        danger.add_row(
            "Reset all settings",
            "Restore every setting to its default. Your rides and workouts are kept.",
            self.reset_all_btn,
        )
        root.addWidget(danger)
        root.addSpacing(16)
        version = _hint_label(f"{APP_NAME} {__version__ if is_release() else '(development version)'}")
        version.setAlignment(Qt.AlignCenter)
        version.setTextInteractionFlags(Qt.TextSelectableByMouse)
        root.addWidget(version)
        root.addStretch(1)

        self.set_rides_dir(rides_dir)
        self.set_workouts_dir(workouts_dir)
        self._refresh_trainer()

    def showEvent(self, event) -> None:
        self._refresh_trainer()
        super().showEvent(event)

    def _refresh_trainer(self) -> None:
        for saved, label, btn, empty in (
            (
                settings.get_trainer(),
                self.trainer_label,
                self.forget_btn,
                "None remembered. The next trainer you connect is saved.",
            ),
            (
                settings.get_hr_device(),
                self.hr_device_label,
                self.forget_hr_btn,
                "None remembered. The next sensor you connect is saved.",
            ),
        ):
            label.setText((saved[1] or saved[0]) if saved else empty)
            btn.setEnabled(saved is not None)

    def _forget_trainer(self) -> None:
        settings.clear_trainer()
        self._refresh_trainer()

    def _forget_hr(self) -> None:
        settings.clear_hr_device()
        self._refresh_trainer()

    def _check_now(self) -> None:
        self.check_now_btn.setEnabled(False)
        self.check_now_label.setText("Checking…")
        self._checker.check_now()

    def _checked(self) -> None:
        self.check_now_btn.setEnabled(True)
        settings.set_dismissed_version("")  # asking again brings back a skipped version
        version = updates.available(asked=True)
        if version is None:
            self.check_now_label.setText(f"{__version__} is the latest version.")
            return
        self.check_now_label.setText(
            f"You have {__version__}. Version {version} is available: see the top right."
        )
        self._on_update_found()

    def _check_failed(self) -> None:
        self.check_now_btn.setEnabled(True)
        self.check_now_label.setText("Couldn't reach GitHub. Check your internet connection and try again.")

    def _reset_all(self) -> None:
        answer = QMessageBox.question(
            self,
            "Reset all settings",
            "Reset all settings to their defaults?\n\nExisting rides and workouts are not deleted or moved.",
            QMessageBox.Reset | QMessageBox.Cancel,
            QMessageBox.Cancel,
        )
        if answer != QMessageBox.Reset:
            return
        if settings.get_rides_dir() != DEFAULT_RIDES_DIR:
            self._on_changed(None)
        if settings.get_workouts_dir() != DEFAULT_WORKOUTS_DIR:
            self._on_workouts_changed(None)
        self.ftp_spin.blockSignals(True)
        self.ftp_spin.setValue(settings.DEFAULT_FTP_W)
        self.ftp_spin.blockSignals(False)
        self.cadence_spin.blockSignals(True)
        self.cadence_spin.setValue(settings.DEFAULT_CADENCE_RPM)
        self.cadence_spin.blockSignals(False)
        self.auto_connect_check.blockSignals(True)
        self.auto_connect_check.setChecked(False)
        self.auto_connect_check.blockSignals(False)
        self.countdown_spin.blockSignals(True)
        self.countdown_spin.setValue(settings.DEFAULT_COUNTDOWN_S)
        self.countdown_spin.blockSignals(False)
        self.show_hr_check.blockSignals(True)
        self.show_hr_check.setChecked(True)
        self.show_hr_check.blockSignals(False)
        self.check_updates_check.blockSignals(True)
        self.check_updates_check.setChecked(True)
        self.check_updates_check.blockSignals(False)
        for spin, default in self._physics_spins:
            spin.blockSignals(True)
            spin.setValue(default)
            spin.blockSignals(False)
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

    def set_workouts_dir(self, path: Path) -> None:
        self.workouts_path_label.setText(str(path))
        self.workouts_reset_btn.setEnabled(path != DEFAULT_WORKOUTS_DIR)

    def _choose_workouts(self) -> None:
        start = self.workouts_path_label.text()
        chosen = QFileDialog.getExistingDirectory(self, "Choose workouts folder", start)
        if chosen:
            self._on_workouts_changed(Path(chosen))

    def _show_log(self) -> None:
        path = settings.log_dir() / settings.LOG_FILE_NAME
        target = path if path.exists() else settings.log_dir()
        reveal_file(target)
