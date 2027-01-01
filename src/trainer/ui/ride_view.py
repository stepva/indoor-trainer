"""Ride view: connect to devices, run a workout, record, export FIT.

Layout (top → bottom):
  • Header bar with title, status pills, connect buttons
  • Status line
  • 5 equal-size metric tiles in one row (POWER · HR · CADENCE · BLOCK LEFT · ELAPSED)
  • Workout profile bar with progress cursor
  • Step caption
  • Keep riding toggle, Start / Pause / Skip / Finish controls
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import Callable
from pathlib import Path

from bleak.backends.device import BLEDevice
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import keep_awake, settings
from ..ble.ftms import BikeSample, FtmsClient, TrainerRefused
from ..ble.hrm import HrmClient
from ..recording.autosave import (
    AUTOSAVE_INTERVAL_S,
    autosave_path,
    clear_autosave,
    write_autosave,
)
from ..recording.fit_writer import write_fit
from ..recording.recorder import Recorder
from ..recording.results import ResultsLog, RideResult, plan_end_s, summarize
from ..workout.clock import MAX_CATCH_UP_S, TickClock
from ..workout.model import Workout
from ..workout.runner import BIAS_LIMIT_W, State, WorkoutRunner
from . import theme
from .summary_view import FinishedRide, compute_stats
from .trend import Trend
from .widgets import MetricTile, StepperTile, ToggleSwitch, WorkoutBar, play_system_sound, reveal_file

log = logging.getLogger(__name__)

# No notification from a sensor for this long → treat its reading as gone
# rather than recording the last value as a flat line.
SENSOR_STALE_S = 5.0

# With Keep riding off, say so for this long before the ride ends: finishing
# disconnects the trainer, so a forgotten toggle can't be fixed afterwards.
ENDING_NOTICE_S = 120

# An endless ride would record zeros forever if the rider just walked away.
IDLE_WARN_S = 60
IDLE_FINISH_S = 300


def _slug(s: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()
    return s or "ride"


def _fmt_time(secs: float) -> str:
    s = int(secs)
    if s >= 3600:
        return f"{s // 3600}:{(s % 3600) // 60:02d}:{s % 60:02d}"
    return f"{s // 60:02d}:{s % 60:02d}"


def _fmt_block_left(secs: float) -> str:
    s = max(0, int(secs))
    return f"{s // 60}:{s % 60:02d}"


# ---------------------------------------------------------------------------
# Connection status pill
# ---------------------------------------------------------------------------


class _ConnectChip(QPushButton):
    """One control for a BLE device: shows its state and connects when clicked."""

    def __init__(self, name: str) -> None:
        super().__init__()
        self._name = name
        self.setFixedHeight(36)
        self.setMinimumWidth(150)
        self.set_state("idle")

    @property
    def state(self) -> str:
        return self._state

    def set_state(self, state: str) -> None:
        """state: 'idle' (click to connect), 'busy' (scanning), 'connected'."""
        self._state = state
        dot, text, fg, bg, border, hover = {
            "idle": (
                "○",
                f"Connect {self._name}",
                theme.PRIMARY_HOVER,
                "rgba(91,141,239,0.12)",
                "1px solid rgba(91,141,239,0.45)",
                "rgba(91,141,239,0.24)",
            ),
            "busy": (
                "◌",
                f"Scanning for {self._name}…",
                theme.TEXT_DIM,
                theme.BG_CARD,
                f"1px solid {theme.BORDER}",
                theme.BG_CARD,
            ),
            "connected": (
                "●",
                f"{self._name[0].upper()}{self._name[1:]} connected",
                theme.TEXT,
                theme.BG_CARD,
                f"1px solid {theme.ACCENT_CADENCE}",
                theme.BG_CARD,
            ),
        }[state]
        self.setText(f"{dot}  {text}")
        self.setCursor(Qt.PointingHandCursor if state == "idle" else Qt.ArrowCursor)
        self.setToolTip(f"Click to scan for your {self._name}" if state == "idle" else "")
        self.setStyleSheet(
            f"QPushButton {{ color: {fg}; background: {bg}; border: {border};"
            f" border-radius: 10px; padding: 0 14px; font-size: 13px;"
            f" font-weight: {'600' if state == 'idle' else '500'}; }}"
            f"QPushButton:hover {{ background: {hover}; }}"
        )

    def mousePressEvent(self, event) -> None:
        if self._state == "idle":
            super().mousePressEvent(event)


# ---------------------------------------------------------------------------
# Ride view
# ---------------------------------------------------------------------------


class RideView(QWidget):
    _bike_sample = Signal(object)
    _trainer_dropped = Signal()
    _hr_value = Signal(int)
    _hr_dropped = Signal()
    _state_changed = Signal(str)
    _finished_with = Signal(object)

    def __init__(
        self,
        rides_dir: Path,
        on_back: Callable[[], None],
        results_log: ResultsLog | None = None,
        on_finished: Callable[[FinishedRide], None] | None = None,
    ) -> None:
        super().__init__()
        self.rides_dir = rides_dir
        self.rides_dir.mkdir(parents=True, exist_ok=True)
        self._on_back = on_back
        self._on_finished = on_finished
        self.results_log = results_log or ResultsLog(rides_dir / "results.json")
        self._last_result: RideResult | None = None
        self._autosave_path: Path | None = None
        self._finish_done = False
        self._ride_ftp: int | None = None  # FTP snapshot taken when the ride starts
        self._plan_revision = 0  # runner.revision the workout bar was last drawn from
        self._idle_s = 0  # seconds without pedalling in the extra block

        self.workout: Workout | None = None
        self.ftms = FtmsClient()
        self.hrm = HrmClient()
        self.recorder = Recorder()
        self.runner: WorkoutRunner | None = None
        self._last_hr_at: float = 0.0
        self._last_bike_at: float = 0.0

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._clock = TickClock()

        # Pre-workout countdown
        self._countdown_left: int = 0
        self._countdown_timer = QTimer(self)
        self._countdown_timer.setInterval(1000)
        self._countdown_timer.timeout.connect(self._countdown_tick)

        self._build_ui()

        self._bike_sample.connect(self._on_bike_sample)
        self._trainer_dropped.connect(self._on_trainer_dropped)
        self._hr_value.connect(self._on_hr)
        self._hr_dropped.connect(self._on_hr_dropped)
        self._state_changed.connect(self.status.setText)
        self._finished_with.connect(self._show_finished_dialog)

    # ---- UI -------------------------------------------------------------

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 18)
        root.setSpacing(14)

        # Header
        top = QHBoxLayout()
        top.setSpacing(10)
        back = QPushButton("←")
        back.setFixedSize(40, 36)
        back.clicked.connect(self._handle_back)
        top.addWidget(back)
        self.title = QLabel("")
        self.title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 18px; font-weight: 600; background: transparent;"
        )
        top.addWidget(self.title)
        self.subtitle = QLabel("")
        self.subtitle.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 12px; background: transparent;")
        top.addWidget(self.subtitle)
        top.addStretch(1)
        self.connect_trainer_btn = _ConnectChip("trainer")
        self.connect_trainer_btn.clicked.connect(self._connect_trainer_clicked)
        top.addWidget(self.connect_trainer_btn)
        self.connect_hr_btn = _ConnectChip("HR")
        self.connect_hr_btn.clicked.connect(self._connect_hr_clicked)
        top.addWidget(self.connect_hr_btn)
        root.addLayout(top)

        # Status line
        self.status = QLabel("Connect your trainer and (optional) HR sensor to begin.")
        self.status.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 13px;")
        root.addWidget(self.status)

        # Tiles page — 5 equal-size metric tiles in a row
        tiles_page = QWidget()
        tiles_row = QHBoxLayout(tiles_page)
        tiles_row.setContentsMargins(0, 0, 0, 0)
        tiles_row.setSpacing(12)
        self.t_power = StepperTile("Power", "watts", theme.ACCENT_POWER)
        self.t_power.plus_clicked.connect(lambda: self._adjust_bias(+5))
        self.t_power.minus_clicked.connect(lambda: self._adjust_bias(-5))
        self.t_hr = MetricTile("Heart rate", "bpm", theme.ACCENT_HR)
        self.t_cadence = MetricTile("Cadence", "rpm", theme.ACCENT_CADENCE)
        self.t_block = MetricTile("Block left", "m:ss", theme.ACCENT_TARGET, max_chars=5)
        self.t_elapsed = MetricTile("Elapsed", "h:mm:ss", theme.ACCENT_TIME, max_chars=5)
        self._power_trend = Trend(smooth_s=3, min_half_range=40)
        self._cadence_trend = Trend(min_half_range=15)
        self._hr_trend = Trend(min_half_range=10)
        self.t_power.set_trend(self._power_trend)
        self.t_cadence.set_trend(self._cadence_trend)
        self.t_hr.set_trend(self._hr_trend)
        for t in (self.t_power, self.t_hr, self.t_cadence, self.t_block, self.t_elapsed):
            t.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            tiles_row.addWidget(t, 1)

        # Countdown page — single massive tile filling the metric row's space
        countdown_page = QWidget()
        cd_layout = QHBoxLayout(countdown_page)
        cd_layout.setContentsMargins(0, 0, 0, 0)
        self.countdown_tile = MetricTile("Get on the bike", "starting in", theme.ACCENT_TARGET, max_chars=2)
        self.countdown_tile.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        cd_layout.addWidget(self.countdown_tile)

        # Stack — defaults to tiles page; we flip to countdown on Start.
        self.metrics_stack = QStackedWidget()
        self.metrics_stack.addWidget(tiles_page)  # index 0
        self.metrics_stack.addWidget(countdown_page)  # index 1
        root.addWidget(self.metrics_stack, 1)

        # Workout profile bar (THE progress visualization)
        self.workout_bar = WorkoutBar(hover_info=True)
        root.addWidget(self.workout_bar)

        # Step caption
        self.step_caption = QLabel("")
        self.step_caption.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 13px; background: transparent;")
        root.addWidget(self.step_caption)

        # Controls
        ctrl = QHBoxLayout()
        self.keep_riding_toggle = ToggleSwitch("Keep riding")
        self.keep_riding_toggle.setToolTip(
            "Don't end the ride with the last block: carry on at its watts until you stop (K)"
        )
        self.keep_riding_toggle.toggled.connect(self._on_keep_riding_toggled)
        self.keep_riding_toggle.setEnabled(False)
        ctrl.addWidget(self.keep_riding_toggle)
        ctrl.addSpacing(6)
        self.ending_notice = QLabel("")
        self.ending_notice.setStyleSheet(
            f"color: {theme.ACCENT_TARGET}; font-size: 15px; font-weight: 600; background: transparent;"
        )
        ctrl.addWidget(self.ending_notice)
        ctrl.addStretch(1)
        self.controls_hint = QLabel("Trainer disconnected")
        self.controls_hint.setStyleSheet(
            f"color: {theme.TEXT_MUTED}; font-size: 12px; background: transparent;"
        )
        ctrl.addWidget(self.controls_hint)
        self.start_btn = QPushButton("Start  ▶")
        self.start_btn.setProperty("primary", True)
        self.start_btn.setFixedHeight(44)
        self.start_btn.setMinimumWidth(140)
        self.start_btn.clicked.connect(self._start)
        self.start_btn.setEnabled(False)
        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setFixedHeight(44)
        self.pause_btn.setMinimumWidth(110)
        self.pause_btn.clicked.connect(self._pause_resume)
        self.pause_btn.setEnabled(False)
        self.lap_btn = QPushButton("Skip step")
        self.lap_btn.setFixedHeight(44)
        self.lap_btn.setMinimumWidth(110)
        self.lap_btn.clicked.connect(self._skip_step)
        self.lap_btn.setEnabled(False)
        self.cooldown_btn = QPushButton("→ Cooldown")
        self.cooldown_btn.setFixedHeight(44)
        self.cooldown_btn.setMinimumWidth(120)
        self.cooldown_btn.setToolTip("Jump straight to the last step (e.g. when you blow up in a ramp test)")
        self.cooldown_btn.clicked.connect(self._skip_to_cooldown)
        self.cooldown_btn.setEnabled(False)
        self.finish_btn = QPushButton("Finish  ⏹")
        self.finish_btn.setProperty("danger", True)
        self.finish_btn.setFixedHeight(44)
        self.finish_btn.setMinimumWidth(120)
        self.finish_btn.clicked.connect(self._finish)
        self.finish_btn.setEnabled(False)
        for b in (self.start_btn, self.pause_btn, self.lap_btn, self.cooldown_btn, self.finish_btn):
            ctrl.addWidget(b)
        root.addLayout(ctrl)

        # Keyboard must never "click" a focused button by accident (spacebar
        # activating Back once navigated a rider out of a live workout).
        for b in (
            back,
            self.connect_trainer_btn,
            self.connect_hr_btn,
            self.start_btn,
            self.pause_btn,
            self.lap_btn,
            self.cooldown_btn,
            self.finish_btn,
        ):
            b.setFocusPolicy(Qt.NoFocus)

        # Keyboard: arrow up/down nudges the ride-wide ERG bias; space pauses; K keeps riding.
        QShortcut(QKeySequence(Qt.Key_Up), self, activated=lambda: self._adjust_bias(+5))
        QShortcut(QKeySequence(Qt.Key_Down), self, activated=lambda: self._adjust_bias(-5))
        QShortcut(QKeySequence(Qt.Key_Space), self, activated=self._pause_resume)
        QShortcut(QKeySequence(Qt.Key_K), self, activated=self._toggle_keep_riding, autoRepeat=False)

    # ---- ERG bias --------------------------------------------------------

    def _adjust_bias(self, delta_w: int) -> None:
        if not self.runner:
            return
        if self.runner.in_extra:
            watts = self.runner.nudge_extra_target(delta_w)
            if watts is None:
                self.status.setText("Free ride · no target to change.")
            else:
                self.status.setText(f"Riding on at {watts} W.")
            self._sync_plan()
            self._update_step_caption()
            return
        bias = self.runner.set_bias(self.runner.bias_w + delta_w)
        self._show_bias()
        if bias == 0:
            self.status.setText("Bias cleared · targets back to plan.")
        else:
            limit = " (limit)" if abs(bias) >= BIAS_LIMIT_W else ""
            self.status.setText(f"Bias {bias:+d} W on every target{limit}.")
        self._update_step_caption()

    def _show_bias(self) -> None:
        bias = self.runner.bias_w if self.runner else 0
        self.workout_bar.set_bias(bias)
        self.t_power.set_unit("watts" if bias == 0 else f"watts · bias {bias:+d} W")

    # ---- workout lifecycle ---------------------------------------------

    def load_workout(self, w: Workout) -> None:
        self.workout = w
        mins = w.total_duration_s // 60
        self.title.setText(w.name)
        self.subtitle.setText(f"{mins} min · {len(w.steps)} steps")
        self.runner = WorkoutRunner(w, self._set_target_async, settings.get_ftp())
        self._ride_ftp = None
        self._idle_s = 0
        self.keep_riding_toggle.setChecked(False)
        self.workout_bar.set_workout(w)
        self._plan_revision = self.runner.revision
        self._show_bias()  # fresh runner → bias back to 0
        self._show_keep_riding()
        self._autosave_path = None
        self._finish_done = False
        self._apply_hr_visibility()
        self._refresh_buttons()
        self._update_step_caption()
        self._reset_tile_values()
        self._maybe_auto_connect()

    def _apply_hr_visibility(self) -> None:
        # Keep a live sensor visible even if the setting was turned off mid-ride.
        show = settings.get_show_hr() or self.hrm.connected
        self.connect_hr_btn.setVisible(show)
        self.t_hr.setVisible(show)

    def _reset_tile_values(self) -> None:
        for t in (self.t_power, self.t_hr, self.t_cadence, self.t_block, self.t_elapsed):
            t.set_value("—")
        self.t_elapsed.set_value("0:00")
        for trend, tile in (
            (self._power_trend, self.t_power),
            (self._cadence_trend, self.t_cadence),
            (self._hr_trend, self.t_hr),
        ):
            trend.clear()
            tile.update()

    def _refresh_buttons(self) -> None:
        connected = self.ftms.connected
        running = self.runner is not None and self.runner.state == State.RUNNING
        paused = self.runner is not None and self.runner.state == State.PAUSED
        idle = self.runner is not None and self.runner.state == State.IDLE
        counting = self._in_countdown
        self.start_btn.setEnabled(connected and idle and not counting)
        self.controls_hint.setVisible(idle and not connected)
        self.start_btn.setToolTip("" if connected else "Connect your trainer first")
        if counting:
            self.pause_btn.setEnabled(True)
            self.pause_btn.setText("Cancel")
        else:
            self.pause_btn.setEnabled(running or paused)
            self.pause_btn.setText("Resume" if paused else "Pause")
        in_extra = self.runner is not None and self.runner.in_extra
        self.lap_btn.setEnabled((running or paused) and not in_extra)
        self.cooldown_btn.setEnabled(running or paused)
        self.finish_btn.setEnabled(running or paused or counting)
        self.keep_riding_toggle.setEnabled(running or paused or idle)

    # ---- BLE: trainer ---------------------------------------------------

    def _connect_trainer_clicked(self) -> None:
        self.connect_trainer_btn.set_state("busy")
        asyncio.ensure_future(self._connect_trainer())

    async def _connect_trainer(self, auto: bool = False) -> None:
        try:
            await self._scan_and_connect_trainer(auto)
        finally:
            self._show_trainer_connected(self.ftms.connected)
            self._refresh_buttons()

    async def _scan_and_connect_trainer(self, auto: bool = False) -> None:
        # auto: only join the remembered trainer and report problems in the
        # status line instead of dialogs, since the user didn't ask for a scan.
        self.status.setText("Looking for your trainer…" if auto else "Scanning for FTMS trainers…")
        try:
            devices = await FtmsClient.scan(timeout=6.0)
        except Exception as exc:
            if auto:
                self.status.setText("Auto-connect failed · click Connect trainer.")
                log.warning("Auto-connect scan failed: %s", exc)
            else:
                QMessageBox.critical(self, "Scan failed", str(exc))
            return
        device = None
        saved = settings.get_trainer()
        if saved:
            device = next((d for d in devices if d.address == saved[0]), None)
        if auto and device is None:
            self.status.setText("Remembered trainer not found · click Connect trainer.")
            return
        if not devices:
            QMessageBox.information(
                self,
                "No trainers",
                (
                    "No trainers were found. Check that it's plugged in, Bluetooth is on, and no other "
                    "app (Zwift, Wahoo…) is connected to it."
                ),
            )
            self.status.setText("No trainers found.")
            return
        if device is None:
            device = await self._pick_device("Pick trainer", devices)
        if device is None:
            self.status.setText("Cancelled.")
            return
        self.status.setText(f"Connecting to {device.name or device.address}…")
        try:
            await self.ftms.connect(
                device, on_sample=self._bike_sample.emit, on_drop=self._trainer_dropped.emit
            )
        except Exception as exc:
            if auto:
                log.warning("Auto-connect failed: %s", exc)
            else:
                QMessageBox.critical(self, "Connect failed", str(exc))
            self.status.setText("Connection failed.")
            return
        settings.set_trainer(device.address, device.name or "")
        play_system_sound("Ping")
        if self.runner and self.runner.state in (State.RUNNING, State.PAUSED):
            # Mid-ride reconnect: the trainer lost its ERG target, so make the
            # next tick send it again (resume() does the same when paused).
            self.runner.last_target_w = None
            self.status.setText("Trainer reconnected · ERG target restored.")
        else:
            self.status.setText(f"Trainer ready · power range {self.ftms.min_w}–{self.ftms.max_w} W.")

    def _maybe_auto_connect(self) -> None:
        if not settings.get_auto_connect():
            return
        want_trainer = (
            settings.get_trainer() is not None
            and not self.ftms.connected
            and self.connect_trainer_btn.state == "idle"
        )
        want_hr = (
            settings.get_show_hr()
            and settings.get_hr_device() is not None
            and not self.hrm.connected
            and self.connect_hr_btn.state == "idle"
        )
        if not (want_trainer or want_hr):
            return
        if want_trainer:
            self.connect_trainer_btn.set_state("busy")
        if want_hr:
            self.connect_hr_btn.set_state("busy")
        asyncio.ensure_future(self._auto_connect(want_trainer, want_hr))

    async def _auto_connect(self, trainer: bool, hr: bool) -> None:
        # One scan at a time: BLE scanners don't like overlapping.
        try:
            if trainer:
                await self._connect_trainer(auto=True)
            if hr:
                await self._connect_hr(auto=True)
        finally:
            self._show_trainer_connected(self.ftms.connected)
            self._show_hr_connected(self.hrm.connected)

    def _show_trainer_connected(self, ok: bool) -> None:
        self.connect_trainer_btn.set_state("connected" if ok else "idle")

    def _on_trainer_dropped(self) -> None:
        self._clear_bike()
        self._show_trainer_connected(False)
        if self._in_countdown:
            self._cancel_countdown()  # don't start a workout with no trainer
        self._refresh_buttons()
        self.status.setText("Trainer disconnected · click Connect trainer to reconnect (Space pauses).")

    def _clear_bike(self) -> None:
        self.recorder.last_power = None
        self.recorder.last_cadence = None
        self.t_power.set_value("—")
        self.t_cadence.set_value("—")

    # ---- BLE: HR --------------------------------------------------------

    def _connect_hr_clicked(self) -> None:
        self.connect_hr_btn.set_state("busy")
        asyncio.ensure_future(self._connect_hr())

    async def _connect_hr(self, auto: bool = False) -> None:
        try:
            await self._scan_and_connect_hr(auto)
        finally:
            self._show_hr_connected(self.hrm.connected)

    async def _scan_and_connect_hr(self, auto: bool = False) -> None:
        self.status.setText(
            "Looking for your HR sensor…"
            if auto
            else "Scanning for HR devices (put your watch into Broadcast HR)…"
        )
        try:
            devices = await HrmClient.scan(timeout=8.0)
        except Exception as exc:
            if auto:
                self.status.setText("HR auto-connect failed · click Connect HR.")
                log.warning("HR auto-connect scan failed: %s", exc)
            else:
                QMessageBox.critical(self, "Scan failed", str(exc))
            return
        device = None
        saved = settings.get_hr_device()
        if saved:
            device = next((d for d in devices if d.address == saved[0]), None)
        if auto and device is None:
            self.status.setText("Remembered HR sensor not found · click Connect HR.")
            return
        if not devices:
            QMessageBox.information(
                self, "No HR devices", "Couldn't find an HR device. Make sure your watch is broadcasting."
            )
            return
        if device is None:
            device = await self._pick_device("Pick HR sensor", devices)
        if device is None:
            return
        try:
            await self.hrm.connect(device, on_hr=self._hr_value.emit, on_drop=self._hr_dropped.emit)
        except Exception as exc:
            if auto:
                self.status.setText("HR connection failed · click Connect HR.")
                log.warning("HR auto-connect failed: %s", exc)
            else:
                QMessageBox.critical(self, "HR connect failed", str(exc))
            return
        settings.set_hr_device(device.address, device.name or "")
        self.status.setText("HR connected.")

    def _show_hr_connected(self, ok: bool) -> None:
        self.connect_hr_btn.set_state("connected" if ok else "idle")

    def _on_hr_dropped(self) -> None:
        self._clear_hr()
        self._show_hr_connected(False)
        self.status.setText("HR sensor disconnected · click Connect HR to reconnect.")

    def _clear_hr(self) -> None:
        self.recorder.last_hr = None
        self.t_hr.set_value("—")

    async def _pick_device(self, title: str, devices: list[BLEDevice]) -> BLEDevice | None:
        labels = [f"{d.name or '(unnamed)'}  ·  {d.address}" for d in devices]
        choice, ok = QInputDialog.getItem(self, title, "Device:", labels, 0, False)
        if not ok:
            return None
        return devices[labels.index(choice)]

    # ---- runner glue ----------------------------------------------------

    async def _set_target_async(self, watts: int) -> None:
        if self.ftms.connected:
            try:
                await self.ftms.set_target_power(watts)
            except TrainerRefused as exc:
                log.warning("Trainer refused %s W: %s", watts, exc)
                self.status.setText(
                    f"The trainer refused {watts} W · reconnect it if the resistance is wrong."
                )
            except Exception as exc:
                log.warning("Failed to send target: %s", exc)
        self.recorder.current_target_w = watts

    def _start(self) -> None:
        if not self.runner or not self.workout:
            return
        if not self.ftms.connected:
            QMessageBox.warning(self, "Not connected", "Connect the trainer first.")
            return
        keep_awake.acquire()
        # Countdown so the rider can get on the bike (0 s = start immediately).
        self._countdown_left = settings.get_countdown_s()
        if self._countdown_left <= 0:
            self._begin_workout()
            return
        self.countdown_tile.set_value(str(self._countdown_left))
        self.metrics_stack.setCurrentIndex(1)
        self.status.setText(f"Get on the bike · starting in {self._countdown_left} s")
        self._countdown_timer.start()
        self._refresh_buttons()
        play_system_sound("Pop")

    def _countdown_tick(self) -> None:
        self._countdown_left -= 1
        if self._countdown_left > 0:
            self.countdown_tile.set_value(str(self._countdown_left))
            self.status.setText(f"Get on the bike · starting in {self._countdown_left} s")
            if self._countdown_left <= 3:
                play_system_sound("Tink")
            return
        self._begin_workout()

    def _begin_workout(self) -> None:
        """Countdown finished (or skipped): start recording and the runner."""
        self._countdown_timer.stop()
        self.metrics_stack.setCurrentIndex(0)
        self._ride_ftp = settings.get_ftp()
        self.runner.ftp = self._ride_ftp
        self.workout_bar.set_workout(self.workout, ftp=self._ride_ftp)
        self.recorder.physics = settings.get_physics()
        self.recorder.start()
        self.runner.start()
        self.recorder.current_step_idx = self.runner.step_idx
        self._finish_done = False
        if self.workout:
            self._autosave_path = autosave_path(
                self.rides_dir, self.workout.name, self.recorder.started_at_unix
            )
        self._clock.reset(time.monotonic())
        self._timer.start()
        self._refresh_buttons()
        self.status.setText("Workout started · pedal!")
        play_system_sound("Glass")

    def _cancel_countdown(self) -> None:
        """Abort a pre-workout countdown back to the idle state."""
        self._countdown_timer.stop()
        self._countdown_left = 0
        keep_awake.release()
        self.metrics_stack.setCurrentIndex(0)
        self.status.setText("Countdown cancelled.")
        self._refresh_buttons()

    @property
    def _in_countdown(self) -> bool:
        return self._countdown_timer.isActive()

    def _pause_resume(self) -> None:
        if self._in_countdown:
            self._cancel_countdown()
            return
        if not self.runner:
            return
        if self.runner.state == State.RUNNING:
            self.runner.pause()
            self.status.setText("Paused.")
        elif self.runner.state == State.PAUSED:
            self.runner.resume()
            self._idle_s = 0  # time to get back on the bike
            self.status.setText("Resumed.")
        self._refresh_buttons()

    def _skip_step(self) -> None:
        if not self.runner:
            return
        crossed = self.runner.skip_step()
        self.recorder.current_step_idx = self.runner.step_idx
        self._sync_plan()
        self._update_step_caption()
        if crossed:
            play_system_sound("Tink")
        elif self.runner.state == State.FINISHED:
            # Skipping the last step ends the workout — save it, don't just stop.
            self._finish()

    def _skip_to_cooldown(self) -> None:
        if self.runner and self.runner.skip_to_last_step():
            self.recorder.current_step_idx = self.runner.step_idx
            self._sync_plan()
            self._update_step_caption()
            self.status.setText("Jumped to the final step · spin it out.")
            play_system_sound("Tink")

    # ---- keep riding ----------------------------------------------------

    def _toggle_keep_riding(self) -> None:
        if self.keep_riding_toggle.isEnabled():
            self.keep_riding_toggle.toggle()

    def _on_keep_riding_toggled(self, on: bool) -> None:
        if not self.runner or self.runner.keep_riding == on:
            return
        self.runner.keep_riding = on
        if on:
            self.status.setText("Keep riding is on · the ride carries on after the last block.")
        elif self.runner.in_extra:
            self.status.setText("Keep riding is off · the ride ends when this block runs out.")
        else:
            self.status.setText("Keep riding is off · the ride ends with the last block.")
        self._show_keep_riding()
        self._update_step_caption()

    def _sync_plan(self) -> None:
        """Redraw what depends on the runner's steps after it added, grew or changed one."""
        r = self.runner
        if r is None or r.revision == self._plan_revision:
            return
        self._plan_revision = r.revision
        self.workout_bar.set_workout(r.workout, ftp=self._ride_ftp)
        self.workout_bar.set_progress(r.elapsed_s, r.step_idx)
        self.keep_riding_toggle.setChecked(r.keep_riding)  # → Cooldown turns it off
        self._show_bias()
        self._show_keep_riding()
        self._refresh_buttons()

    def _show_keep_riding(self) -> None:
        """Bar, block tile and "ends in" notice for the current keep-riding state."""
        r = self.runner
        if r is None:
            return
        extra_open = r.in_extra and r.keep_riding
        self.workout_bar.set_open_ended(r.keep_riding, r.step_idx if r.in_extra else -1)
        self.t_block.set_label("Extra time" if extra_open else "Block left")
        if r.state in (State.RUNNING, State.PAUSED):
            self.t_block.set_value(_fmt_block_left(r.step_elapsed_s if extra_open else r.step_remaining_s))
        ending = (
            r.state in (State.RUNNING, State.PAUSED)
            and r.on_last_step
            and not r.keep_riding
            and r.step_remaining_s <= ENDING_NOTICE_S
        )
        self.ending_notice.setText(
            f"Ends in {_fmt_block_left(r.step_remaining_s)} · K to keep riding" if ending else ""
        )

    def _check_idle(self, due: int) -> bool:
        """Finish an extra block nobody is riding. Returns True if it ended the ride."""
        r = self.recorder
        pedalling = bool(r.last_power or r.last_cadence)
        # After a stalled timer the readings are stale, which says nothing about the rider.
        if not self.runner.in_extra or pedalling or due > SENSOR_STALE_S:
            if self._idle_s >= IDLE_WARN_S:
                self.status.setText("Welcome back · riding on.")
            self._idle_s = 0
            return False
        self._idle_s += due
        if self._idle_s >= IDLE_FINISH_S:
            log.info("No pedalling for %d s after the plan ended; finishing the ride", self._idle_s)
            if self._idle_s < len(r.records):
                del r.records[-self._idle_s :]
            self._finish()
            return True
        if self._idle_s >= IDLE_WARN_S:
            left = _fmt_block_left(IDLE_FINISH_S - self._idle_s)
            self.status.setText(f"No pedalling · saving and finishing in {left} (Space pauses).")
        return False

    def _plan_end_s(self) -> int | None:
        # Every ride that ends by itself has one last record past the plan; that isn't extra riding.
        if self.runner is None or not self.runner.extra_started:
            return None
        return plan_end_s(self.recorder.records, self.runner.planned_steps)

    def _maybe_autosave(self) -> None:
        """Dump the ride to disk once a minute so a crash can't lose it."""
        if self._autosave_path is None or not self.workout:
            return
        if int(self.recorder.elapsed_s) % AUTOSAVE_INTERVAL_S != 0:
            return
        try:
            write_autosave(
                self._autosave_path,
                workout_name=self.workout.name,
                ftp_w=self._ride_ftp,
                ftp_test=self.workout.ftp_test,
                started_at_unix=self.recorder.started_at_unix,
                records=self.recorder.records,
                plan_end_s=self._plan_end_s(),
            )
        except Exception:
            log.exception("Autosave failed")

    def _finish(self) -> None:
        if not self.runner or self._finish_done:
            return
        if self._in_countdown:
            self._cancel_countdown()
            return
        self._finish_done = True
        keep_awake.release()
        self._timer.stop()
        self.runner.finish()
        self._show_keep_riding()  # drops the "ends in" notice
        out: Path | None = None
        payload: FinishedRide | None = None
        self._last_result = None
        if self.recorder.records and self.workout:
            self._last_result = summarize(
                self.workout.name,
                self.recorder.started_at_unix,
                self.recorder.records,
                ftp_test=self.workout.ftp_test,
                ftp_w=self._ride_ftp,
                plan_end_s=self._plan_end_s(),
            )
            ts = time.strftime("%Y%m%d-%H%M%S", time.localtime(self.recorder.started_at_unix))
            base = f"{ts}__{_slug(self.workout.name)}"
            out = self.rides_dir / f"{base}.fit"
            try:
                write_fit(
                    out_path=out,
                    workout=self.workout,
                    started_at_unix=self.recorder.started_at_unix,
                    records=self.recorder.records,
                    ftp_w=self._ride_ftp,
                )
            except Exception as exc:
                log.exception("FIT write failed")
                QMessageBox.warning(self, "FIT export failed", str(exc))
                out = None
            self._last_result.fit_file = out.name if out is not None else None
            self.results_log.append(self._last_result)
            if out is not None and self._autosave_path is not None:
                clear_autosave(self._autosave_path)  # FIT is safe; drop the backup
            stats = compute_stats(
                self.workout.name,
                self.recorder.started_at_unix,
                self.recorder.records,
                self._ride_ftp,
                self.workout.ftp_test,
            )
            payload = FinishedRide(
                workout=self.workout,
                records=list(self.recorder.records),
                stats=stats,
                fit_path=out,
                png_path=self.rides_dir / f"{base}.png",
                result=self._last_result,
            )
        asyncio.ensure_future(self._teardown_ble())
        play_system_sound("Hero")
        self._refresh_buttons()
        self._finished_with.emit(payload)

    async def _teardown_ble(self) -> None:
        try:
            await self.ftms.disconnect()
        except Exception:
            pass
        try:
            await self.hrm.disconnect()
        except Exception:
            pass
        # So the next ride can connect again.
        self._show_trainer_connected(False)
        self._show_hr_connected(False)
        self._refresh_buttons()

    def _show_finished_dialog(self, payload: FinishedRide | None) -> None:
        if payload is None:
            QMessageBox.information(self, "Finished", "Workout finished. No data was recorded.")
            return
        if self._on_finished is not None:
            # Hand off to the summary page (renders + saves the share image).
            self._on_finished(payload)
            return
        # Fallback: plain dialog when no summary page is wired in.
        msg = QMessageBox(self)
        msg.setWindowTitle("Finished")
        s = payload.stats
        text = (
            f"Workout saved.\n\n"
            f"Duration: {s.duration_s // 60} min {s.duration_s % 60:02d} s\n"
            f"Distance: {s.distance_km:.2f} km"
        )
        if s.avg_power_w is not None:
            text += f"\nAvg power: {s.avg_power_w} W"
        if s.ftp_estimate_w is not None:
            text += f"\n\n★ Estimated FTP: {s.ftp_estimate_w} W (0.75 × best 1 min)"
        text += f"\nFIT: {payload.fit_path}"
        msg.setText(text)
        reveal_fit = msg.addButton("Reveal FIT", QMessageBox.ActionRole)
        msg.addButton(QMessageBox.Ok)
        msg.exec()
        if msg.clickedButton() is reveal_fit and payload.fit_path is not None:
            reveal_file(payload.fit_path)

    # ---- 1 Hz tick ------------------------------------------------------

    def _tick(self) -> None:
        if not self.runner:
            return
        now = time.monotonic()
        if self.recorder.last_hr is not None and now - self._last_hr_at > SENSOR_STALE_S:
            self._clear_hr()
        if (
            self.recorder.last_power is not None or self.recorder.last_cadence is not None
        ) and now - self._last_bike_at > SENSOR_STALE_S:
            self._clear_bike()
        if self.runner.state == State.RUNNING:
            due = self._clock.due(now)
            if due > MAX_CATCH_UP_S:
                # Probably the computer slept: don't invent minutes of riding.
                log.warning("Ride timer stalled for %d s; pausing the ride", due)
                self.runner.pause()
                self.status.setText("Paused · the ride timer stalled (did the computer sleep?).")
                self._refresh_buttons()
                due = 0
            elif due > 1:
                log.warning("Ride timer ran %d s late; catching up", due - 1)
            step_changed = False
            for _ in range(due):
                result = self.runner.tick()
                self.recorder.current_step_idx = self.runner.step_idx
                self.recorder.tick(1.0)
                self._push_trends()
                self._maybe_autosave()
                step_changed |= result.step_changed
                if result.finished:
                    # Auto-save the ride the moment the workout ends — don't rely
                    # on the rider pressing Finish.
                    self._finish()
                    return
            if self._check_idle(due):
                return
            self._sync_plan()
            self.workout_bar.set_progress(self.runner.elapsed_s, self.runner.step_idx)
            if step_changed:
                if self.runner.in_extra:
                    self.status.setText("Plan done · riding on. +/− sets the watts, Finish ends the ride.")
                # Distinct tone for the start of a new block.
                play_system_sound("Glass")
        else:
            self._clock.reset(now)
        self._update_displays()
        self._update_step_caption()
        if self.runner.state == State.FINISHED:
            self._timer.stop()
            self._finish()  # idempotent — saves the ride if nothing else has

    def _push_trends(self) -> None:
        r = self.recorder
        step = self.runner.current_step if self.runner else None
        power_target = (
            self.runner.biased_watts(step, self.runner.step_elapsed_s) if step and step.is_erg() else None
        )
        self._power_trend.push(r.last_power, power_target)
        # Workouts have no per-step cadence yet; when they do it should replace this.
        self._cadence_trend.push(r.last_cadence, settings.get_preferred_cadence())
        self._hr_trend.push(r.last_hr)
        for t in (self.t_power, self.t_cadence, self.t_hr):
            t.update()

    def _update_displays(self) -> None:
        r = self.recorder
        if r.last_power is not None:
            self.t_power.set_value(str(r.last_power))
            self.t_power.set_accent(
                theme.zone_color_for_watts(r.last_power, self._ride_ftp or settings.get_ftp()).name()
            )
        if r.last_cadence is not None:
            self.t_cadence.set_value(f"{int(r.last_cadence)}")
        if r.last_hr is not None:
            self.t_hr.set_value(str(r.last_hr))
        self.t_elapsed.set_value(_fmt_time(r.elapsed_s))
        self._show_keep_riding()

    def _update_step_caption(self) -> None:
        if not self.runner or not self.workout:
            return
        step = self.runner.current_step
        if step is None:
            self.step_caption.setText("Done.")
            return
        n = len(self.runner.workout.steps)
        if step.is_erg():
            target_txt = f"target {self.runner.biased_watts(step, self.runner.step_elapsed_s)} W"
            if self.runner.bias_w:
                target_txt += f" ({self.runner.bias_w:+d})"
        else:
            target_txt = "free ride"
        if self.runner.in_extra and self.runner.keep_riding:
            self.step_caption.setText(
                f"{step.label} · {target_txt} · {_fmt_time(self.runner.step_elapsed_s)} past the plan"
            )
            return
        self.step_caption.setText(
            f"Step {self.runner.step_idx + 1}/{n} · {step.label or step.kind} · "
            f"{target_txt} · {_fmt_time(self.runner.step_elapsed_s)} / {_fmt_time(step.duration_s)}"
        )

    # ---- BLE callbacks (signals) ---------------------------------------

    def _on_bike_sample(self, sample: BikeSample) -> None:
        self._last_bike_at = time.monotonic()
        if sample.power_w is not None:
            self.recorder.last_power = sample.power_w
        if sample.cadence_rpm is not None:
            self.recorder.last_cadence = sample.cadence_rpm
        # Trainer-reported speed is ignored — we compute virtual speed from power
        # in the Recorder for proper response to effort.

    def _on_hr(self, bpm: int) -> None:
        self.recorder.last_hr = bpm
        self._last_hr_at = time.monotonic()

    # ---- back -----------------------------------------------------------

    def _handle_back(self) -> None:
        if self._in_countdown:
            self._cancel_countdown()
        if self.runner and self.runner.state in (State.RUNNING, State.PAUSED):
            r = QMessageBox.question(
                self,
                "Leave workout?",
                "A workout is in progress. Finish and save the FIT first?",
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
            )
            if r == QMessageBox.Cancel:
                return
            if r == QMessageBox.Yes:
                self._finish()
            elif self._autosave_path is not None:
                clear_autosave(self._autosave_path)  # rider chose to discard
        keep_awake.release()
        self._timer.stop()
        asyncio.ensure_future(self._teardown_ble())
        self._on_back()
