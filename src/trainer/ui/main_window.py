"""Main window: a stacked container that swaps between Library / Builder / Ride."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox, QStackedWidget, QVBoxLayout, QWidget

from .. import APP_NAME, settings
from ..recording.autosave import recover_autosaves
from ..recording.results import (
    ResultsLog,
    RideResult,
    _records_from_fit,
    backfill_from_fit_dir,
    ftp_from_fit,
)
from ..workout.library import WorkoutLibrary, match_workout
from ..workout.model import Workout
from .builder_view import WorkoutBuilderView
from .library_view import LibraryView
from .nav_bar import NavBar
from .ride_view import RideView
from .rides_view import RidesView, delete_ride
from .settings_view import SettingsView
from .summary_view import FinishedRide, SummaryView, apply_plan_targets, compute_stats
from .update_notice import UpdateNotice

log = logging.getLogger(__name__)


class MainWindow(QMainWindow):
    def __init__(self, *, workouts_dir: Path, rides_dir: Path) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1280, 860)
        self.setMinimumSize(1100, 760)

        self.library = WorkoutLibrary(workouts_dir)
        self.results_log = ResultsLog(rides_dir / "results.json")
        recover_autosaves(rides_dir, self.results_log)  # rides lost to a crash -> FIT
        backfill_from_fit_dir(self.results_log, rides_dir)  # import pre-log FIT rides

        self.stack = QStackedWidget()
        self.update_notice = UpdateNotice()
        self.nav = NavBar(
            [
                ("Workouts", self._show_library),
                ("Past rides", self._show_rides),
                ("Settings", self._show_settings),
            ],
            right=self.update_notice,
        )
        central = QWidget()
        col = QVBoxLayout(central)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        col.addWidget(self.nav)
        col.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.library_view = LibraryView(
            self.library,
            on_start=self._open_ride,
            on_edit=self._open_builder,
            results_log=self.results_log,
        )
        self.stack.addWidget(self.library_view)

        self.ride_view = RideView(
            rides_dir,
            on_back=self._show_last_tab,
            results_log=self.results_log,
            on_finished=self._show_ride_summary,
        )
        self.stack.addWidget(self.ride_view)

        self.rides_view = RidesView(
            self.results_log,
            rides_dir,
            on_summary=self._open_past_summary,
            list_workouts=self.library.list,
            on_ride_again=self._open_ride,
        )
        self.stack.addWidget(self.rides_view)

        self.summary_view = SummaryView(on_done=self._show_last_tab, on_discard=self._discard_finished_ride)
        self.stack.addWidget(self.summary_view)
        self._rides_dir = rides_dir
        self._finished_ride: FinishedRide | None = None

        self.settings_view = SettingsView(
            rides_dir,
            workouts_dir,
            on_rides_dir_changed=self._change_rides_dir,
            on_workouts_dir_changed=self._change_workouts_dir,
            on_update_found=self.update_notice.show_found,
        )
        self.stack.addWidget(self.settings_view)

        self._tabs = [self.library_view, self.rides_view, self.settings_view]
        self._last_tab = 0
        self.stack.currentChanged.connect(self._screen_changed)
        self._builder_view: WorkoutBuilderView | None = None
        self._show_library()
        self._screen_changed(0)  # the library was already current, so no signal
        if os.environ.get("TRAINER_DEV"):
            self._setup_dev_mode()

    # ---- dev mode (uv run trainer-dev) ---------------------------------

    def _setup_dev_mode(self) -> None:
        def restart() -> None:
            app = QApplication.instance()
            app.setProperty("dev_restart", True)
            app.quit()

        QShortcut(QKeySequence("Ctrl+R"), self, activated=restart)

    def _screen_changed(self, _index: int) -> None:
        """Tabs only show on the main screens, so a live ride can't be left by a stray click."""
        screen = self.stack.currentWidget()
        on_tab = screen in self._tabs
        self.nav.setVisible(on_tab)
        if on_tab:
            self._last_tab = self._tabs.index(screen)
            self.nav.set_current(self._last_tab)
            self.update_notice.refresh()  # the setting may have changed

    def _show_last_tab(self) -> None:
        """Back to the tab a ride or summary was opened from."""
        (self._show_library, self._show_rides, self._show_settings)[self._last_tab]()

    def _show_library(self) -> None:
        self.library_view.refresh()
        self.stack.setCurrentWidget(self.library_view)

    def _show_rides(self) -> None:
        self.rides_view.refresh()
        self.stack.setCurrentWidget(self.rides_view)

    def _show_settings(self) -> None:
        self.stack.setCurrentWidget(self.settings_view)

    def _change_rides_dir(self, path: Path | None) -> None:
        """Persist the new rides folder and point every view at it (None = default)."""
        new_dir = path or settings.DEFAULT_RIDES_DIR
        try:
            new_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.warning(self, "Folder unavailable", f"Could not use {new_dir}:\n{exc}")
            return
        settings.set_rides_dir(path)
        self._rides_dir = new_dir
        self.ride_view.rides_dir = new_dir
        self.rides_view._rides_dir = new_dir
        self.results_log.path = new_dir / "results.json"
        recover_autosaves(new_dir, self.results_log)
        backfill_from_fit_dir(self.results_log, new_dir)
        self.rides_view.refresh()
        self.settings_view.set_rides_dir(new_dir)

    def _change_workouts_dir(self, path: Path | None) -> None:
        """Persist the new workouts folder and reload the library from it (None = default)."""
        new_dir = path or settings.DEFAULT_WORKOUTS_DIR
        try:
            new_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.warning(self, "Folder unavailable", f"Could not use {new_dir}:\n{exc}")
            return
        settings.set_workouts_dir(path)
        self.library.root = new_dir
        self.library_view.refresh()
        self.settings_view.set_workouts_dir(new_dir)

    def _open_builder(self, workout: Workout | None) -> None:
        wk = workout if workout is not None else Workout(name="New Workout")
        view = WorkoutBuilderView(
            wk,
            on_save=self._save_from_builder,
            on_cancel=self._show_library,
        )
        if self._builder_view is not None:
            self.stack.removeWidget(self._builder_view)
            self._builder_view.deleteLater()
        self._builder_view = view
        self.stack.addWidget(view)
        self.stack.setCurrentWidget(view)

    def _save_from_builder(self, w: Workout, old_name: str) -> None:
        self.library.save(w, old_name=old_name)
        self._show_library()

    def _open_ride(self, w: Workout) -> None:
        self.ride_view.load_workout(w)
        self.stack.setCurrentWidget(self.ride_view)

    # ---- ride summary ----------------------------------------------------

    def _show_ride_summary(self, ride: FinishedRide) -> None:
        """A workout just finished: show the summary page + save the share PNG."""
        self.summary_view.show_ride(
            ride.workout,
            ride.records,
            ride.stats,
            ride.fit_path,
            ride.png_path,
            write_png=True,
            discardable=ride.result is not None,
        )
        self._finished_ride = ride
        self.stack.setCurrentWidget(self.summary_view)
        self._offer_ftp_update(ride)

    def _discard_finished_ride(self) -> None:
        ride = self._finished_ride
        if ride is None or ride.result is None:
            return
        if delete_ride(self, self._rides_dir, self.results_log, ride.result):
            self._finished_ride = None
            self._show_last_tab()

    def _offer_ftp_update(self, ride: FinishedRide) -> None:
        """After an FTP test, offer to adopt the estimated FTP as the setting."""
        estimate = ride.stats.ftp_estimate_w
        if not ride.workout.ftp_test or estimate is None:
            return
        current = settings.get_ftp()
        box = QMessageBox(self)
        box.setWindowTitle("Update FTP?")
        box.setText(f"Estimated FTP: {estimate} W (0.75 × best 1 min).\nYour current FTP is {current} W.")
        update = box.addButton("Update FTP", QMessageBox.AcceptRole)
        box.addButton("Keep current", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is update:
            settings.set_ftp(estimate)
            self.settings_view.set_ftp(estimate)

    def _open_past_summary(self, result: RideResult) -> None:
        """Rebuild the summary page (and share PNG) for a past ride's FIT file."""
        if not result.fit_file:
            return
        fit_path = self._rides_dir / result.fit_file
        try:
            records, _ = _records_from_fit(fit_path)
        except Exception as exc:
            log.exception("Could not read %s", fit_path)
            QMessageBox.warning(self, "Summary unavailable", f"Could not read {fit_path.name}:\n{exc}")
            return
        # Find the workout for the structure chart; names may have drifted, so
        # match loosely and fall back to traces-only if nothing fits.
        workout = match_workout(self.library.list(), result.workout_name)
        ftp = result.ftp_w or ftp_from_fit(fit_path) or settings.get_ftp()
        apply_plan_targets(records, workout, ftp, result.plan_end_s)
        stats = compute_stats(
            result.workout_name,
            result.started_at_unix,
            records,
            ftp,
            workout.ftp_test if workout else None,
        )
        self.summary_view.show_ride(
            workout,
            records,
            stats,
            fit_path,
            fit_path.with_suffix(".png"),
            write_png=True,
        )
        self.stack.setCurrentWidget(self.summary_view)
