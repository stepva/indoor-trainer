"""Moving between screens in the real window."""

from __future__ import annotations

import time

import pytest

from trainer.recording.results import RideResult
from trainer.workout.model import Step, Workout


@pytest.fixture
def window(tmp_path):
    from PySide6.QtWidgets import QApplication

    from trainer.ui.main_window import MainWindow

    _app = QApplication.instance() or QApplication([])
    w = MainWindow(workouts_dir=tmp_path / "workouts", rides_dir=tmp_path / "rides")
    yield w
    w.deleteLater()


def current_tab(window) -> str:
    return next(b.text() for b in window.nav.buttons if b.isChecked())


def test_each_tab_opens_its_screen(window):
    assert window.stack.currentWidget() is window.library_view and current_tab(window) == "Workouts"
    screens = [window.library_view, window.rides_view, window.settings_view]
    for button, screen in reversed(list(zip(window.nav.buttons, screens))):
        button.click()
        assert window.stack.currentWidget() is screen and button.isChecked()
        assert not window.nav.isHidden()


def test_tabs_are_hidden_while_riding_or_editing(window):
    w = Workout(name="A", steps=[Step()])
    window._open_ride(w)
    assert window.nav.isHidden()
    window.ride_view._on_back()
    assert not window.nav.isHidden() and window.stack.currentWidget() is window.library_view
    window._open_builder(w)
    assert window.nav.isHidden()
    window._save_from_builder(w, "A")
    assert not window.nav.isHidden() and current_tab(window) == "Workouts"


@pytest.mark.parametrize("tab", [1, 2])
def test_closing_a_summary_returns_to_where_it_was_opened(window, tab):
    from trainer.ui.summary_view import compute_stats

    window.nav.buttons[tab].click()
    screen = window.stack.currentWidget()
    window.summary_view.show_ride(None, [], compute_stats("A", time.time(), [], 200), None, None)
    window.stack.setCurrentWidget(window.summary_view)
    assert window.nav.isHidden()
    window.summary_view._on_done()
    assert window.stack.currentWidget() is screen and window.nav.buttons[tab].isChecked()


def test_opening_a_tab_shows_new_rides(window):
    window.results_log.append(RideResult(time.time(), "A", 60, 0.0, None, None, None, None, power_trace=[]))
    window.nav.buttons[1].click()
    assert window.rides_view.count_label.text() == "1 ride"
