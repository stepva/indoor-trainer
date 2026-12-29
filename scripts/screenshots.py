"""Regenerate the README screenshots: `uv run python scripts/screenshots.py`.

Opens the real app window on temporary folders and settings, rides a few workouts with a
simulated rider and trainer (no Bluetooth), and saves PNGs to docs/screenshots/. Your own
rides, workouts and settings are never read. Run it on macOS so fonts match the real app.
"""

from __future__ import annotations

import asyncio
import os
import random
import tempfile
import time
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
FTP_W = 230

LIBRARY = [
    "First Ride",
    "Tempo Express",
    "Sweet Spot Express",
    "60 min Endurance",
    "3x9 Over-Unders",
    "4x8 Threshold",
    "4x4 VO2 Max",
]
# (days ago, start hour, workout), oldest first. The last one is shown on the summary page.
PAST_RIDES = [
    (19, 18, "First Ride"),
    (16, 7, "Sweet Spot Express"),
    (13, 10, "60 min Endurance"),
    (10, 18, "4x4 VO2 Max"),
    (8, 7, "Tempo Express"),
    (5, 18, "3x9 Over-Unders"),
    (3, 7, "Sweet Spot Express"),
    (1, 18, "4x8 Threshold"),
]
LIVE_WORKOUT = "3x9 Over-Unders"
LIVE_SECONDS = 33 * 60 + 40


class FakeTrainer:
    connected = True
    min_w, max_w = 0, 1500

    async def set_target_power(self, _watts: int) -> None: ...

    async def disconnect(self) -> None: ...


class FakeHrm:
    connected = True

    async def disconnect(self) -> None: ...


class OneSecond:
    """Ride clock that says one second is due on every tick."""

    def reset(self, _now: float) -> None: ...

    def due(self, _now: float) -> int:
        return 1


async def ride(
    view, workout, rng: random.Random, seconds: int | None = None, started_at: float | None = None
):
    """Ride `workout` on the real ride screen, to the end or for `seconds`."""
    view.load_workout(workout)
    view._show_trainer_connected(True)
    view._show_hr_connected(True)
    view._begin_workout()
    view._timer.stop()
    view._autosave_path = None
    if started_at is not None:
        view.recorder.started_at_unix = started_at
    power, hr, cadence = 60.0, 88.0, 86.0
    for t in range(seconds or workout.total_duration_s + 1):
        target = view.recorder.current_target_w or 100
        power += (target - power) * 0.35
        hr_goal = 82 + 80 * power / FTP_W + 6 * t / 3600
        hr += (hr_goal - hr) * 0.02
        cadence += (90 - cadence) * 0.1 + rng.gauss(0, 0.8)
        view._last_bike_at = view._last_hr_at = time.monotonic()
        view.recorder.last_power = max(0, round(power + rng.gauss(0, 3.5)))
        view.recorder.last_cadence = cadence
        view.recorder.last_hr = round(hr + rng.gauss(0, 0.6))
        view._tick()
        await asyncio.sleep(0)  # lets the ERG target write run
    await asyncio.sleep(0)


async def capture(app, tmp: Path) -> None:
    from PySide6.QtCore import Qt

    from trainer import settings
    from trainer.ui import ride_view as ride_view_mod
    from trainer.ui.main_window import MainWindow

    settings.set_ftp(FTP_W)
    ride_view_mod.play_system_sound = lambda _name: None
    rng = random.Random(7)

    window = MainWindow(workouts_dir=tmp / "Workouts", rides_dir=tmp / "Rides")
    window.library.import_examples([w for w in window.library.available_examples() if w.name in LIBRARY])
    workouts = {w.name: w for w in window.library.list()}
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.resize(1280, 860)
    window.show()

    def save(name: str) -> None:
        for _ in range(5):
            app.processEvents()
        path = OUT / f"{name}.png"
        if not window.grab().save(str(path)):
            raise RuntimeError(f"could not write {path}")
        print(path)

    view = window.ride_view
    view.ftms, view.hrm, view._clock = FakeTrainer(), FakeHrm(), OneSecond()

    for days_ago, hour, name in PAST_RIDES:
        day = time.localtime(time.time() - days_ago * 86400)
        start = time.mktime((day.tm_year, day.tm_mon, day.tm_mday, hour, rng.randrange(60), 0, 0, 0, -1))
        await ride(view, workouts[name], rng, started_at=start)
    window.stack.setCurrentWidget(window.summary_view)
    save("summary")

    window._show_rides()
    save("past-rides")

    window._show_library()
    save("library")

    window._open_ride(workouts[LIVE_WORKOUT])
    await ride(view, workouts[LIVE_WORKOUT], rng, seconds=LIVE_SECONDS)
    save("ride")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        # Before anything reads settings, so the user's real ones are never touched.
        os.environ["TRAINER_SETTINGS_DIR"] = str(Path(tmp) / "settings")

        from PySide6.QtGui import QFont
        from PySide6.QtWidgets import QApplication

        from trainer.ui import theme

        app = QApplication([])
        app.setStyle("Fusion")
        font = QFont()
        font.setPointSize(13)
        app.setFont(font)
        app.setStyleSheet(theme.QSS)
        asyncio.run(capture(app, Path(tmp)))


if __name__ == "__main__":
    main()
