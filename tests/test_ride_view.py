"""The live ride screen end to end, with fake sensors: what the rider sees and what gets saved."""

from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace

import pytest

from trainer import settings
from trainer.ble.ftms import BikeSample, TrainerRefused
from trainer.recording.autosave import AUTOSAVE_INTERVAL_S
from trainer.ui import ride_view as rv
from trainer.workout.clock import MAX_CATCH_UP_S
from trainer.workout.model import Step, Workout
from trainer.workout.runner import State


class FakeClient:
    """Stands in for FtmsClient or HrmClient."""

    min_w, max_w = 0, 800

    def __init__(self, devices=(), fail: Exception | None = None) -> None:
        self.devices, self.fail = list(devices), fail
        self.connected = False
        self.sent: list[int] = []

    async def scan(self, timeout: float = 0) -> list:
        return self.devices

    async def connect(self, device, on_value=None, on_drop=None, *, on_sample=None, on_hr=None) -> None:
        if self.fail:
            raise self.fail
        self.device, self.connected = device, True
        self.on_value, self.on_drop = on_value or on_sample or on_hr, on_drop

    async def disconnect(self) -> None:
        self.connected = False

    async def set_target_power(self, watts: int) -> None:
        self.sent.append(watts)

    def drop(self) -> None:
        self.connected = False
        self.on_drop()


D500 = SimpleNamespace(address="AA", name="D500")
GARMIN = SimpleNamespace(address="BB", name="Garmin")


@pytest.fixture
def workout() -> Workout:
    return Workout(
        name="Two Blocks",
        steps=[
            Step(kind="steady", duration_s=200, target_pct=100, label="Main"),
            Step(kind="steady", duration_s=100, target_pct=50, label="Cooldown"),
        ],
    )


class Screen:
    def __init__(self, tmp_path, monkeypatch) -> None:
        self.dir = tmp_path
        self.now = 1000.0
        self.sounds: list[str] = []
        self.finished: list = []
        self.dialogs: list[str] = []
        self.trainer, self.hr = FakeClient([D500]), FakeClient([GARMIN])
        monkeypatch.setattr(time, "monotonic", lambda: self.now)
        monkeypatch.setattr(rv, "play_system_sound", self.sounds.append)
        for kind in ("critical", "information", "warning"):
            monkeypatch.setattr(rv.QMessageBox, kind, lambda _p, title, *_a: self.dialogs.append(title))
        self._install(monkeypatch)
        self.view = rv.RideView(tmp_path, on_back=lambda: None, on_finished=self.finished.append)

    def _install(self, monkeypatch) -> None:
        for name, client in (("FtmsClient", self.trainer), ("HrmClient", self.hr)):
            factory = lambda client=client: client  # noqa: E731
            factory.scan = client.scan
            monkeypatch.setattr(rv, name, factory)

    async def settle(self) -> None:
        for _ in range(10):
            await asyncio.sleep(0)

    async def connect(self) -> None:
        settings.set_trainer("AA", "D500")
        settings.set_hr_device("BB", "Garmin")
        self.view._connect_trainer_clicked()
        self.view._connect_hr_clicked()
        await self.settle()

    async def start(self, workout: Workout) -> None:
        settings.set_countdown_s(0)
        self.view.load_workout(workout)
        await self.connect()
        self.view._start()
        self.view._timer.stop()

    def tick(self, elapsed: float = 1.0) -> None:
        self.now += elapsed
        self.view._tick()

    def seconds(self, n: int, power: int | None = 150, hr: int | None = 140) -> None:
        for _ in range(n):
            if power is not None:
                self.trainer.on_value(BikeSample(power_w=power, cadence_rpm=88.0))
            if hr is not None:
                self.hr.on_value(hr)
            self.tick()

    @property
    def results(self) -> list[dict]:
        path = self.dir / "results.json"
        return json.loads(path.read_text()) if path.exists() else []

    @property
    def autosaves(self) -> list:
        return list(self.dir.glob(".autosave__*"))


@pytest.fixture
def play(tmp_path, monkeypatch):
    """Run an async scenario against a fresh ride screen."""
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])

    def run(scenario) -> None:
        async def body():
            await scenario(Screen(tmp_path, monkeypatch))

        asyncio.run(body())

    return run


# ---- riding ---------------------------------------------------------------


def test_whole_ride_is_saved_once_and_handed_on(play, workout):
    async def go(s):
        await s.start(workout)
        assert s.sounds[-1] == "Glass"
        s.seconds(150)
        assert s.view.t_power._value == "150" and s.view.t_hr._value == "140"
        assert s.view.step_caption.text() == "Step 1/2 · Main · target 200 W · 02:30 / 03:20"
        assert len(s.autosaves) == 1
        s.seconds(151)
        s.view._finish()
        s.tick()
        [ride] = s.finished
        assert len(s.results) == 1 and s.results[0]["duration_s"] == 301
        assert ride.fit_path.exists() and ride.result.fit_file == ride.fit_path.name
        assert ride.png_path == ride.fit_path.with_suffix(".png")
        assert ride.stats.avg_power_w == 150
        assert not s.autosaves
        await s.settle()
        assert not s.trainer.connected and not s.hr.connected
        assert s.view.connect_trainer_btn.state == "idle"

    play(go)


def test_refused_target_is_shown_to_the_rider(play, workout):
    async def go(s):
        async def refuse(_watts):
            raise TrainerRefused(0x05, 0x04)

        s.trainer.set_target_power = refuse
        await s.start(workout)
        s.seconds(1)
        await s.settle()
        assert "refused 200 W" in s.view.status.text()

    play(go)


def test_targets_are_sent_on_change_only(play, workout):
    async def go(s):
        await s.start(workout)
        for _ in range(205):
            s.seconds(1)
            await s.settle()
        assert s.trainer.sent == [200, 100]
        s.view._adjust_bias(+5)
        s.seconds(1)
        await s.settle()
        assert s.trainer.sent == [200, 100, 105]
        s.seconds(1)
        assert s.view.recorder.records[-1].target_w == 105

    play(go)


def test_silent_sensors_are_cleared_not_flatlined(play, workout):
    async def go(s):
        await s.start(workout)
        s.seconds(10)
        for _ in range(8):
            s.tick()
        records = s.view.recorder.records
        assert records[13].power_w == 150 and records[13].hr_bpm == 140
        assert records[-1].power_w is None and records[-1].hr_bpm is None
        assert s.view.t_power._value == "—" and s.view.t_hr._value == "—"
        s.seconds(1)
        assert records[-1].power_w == 150

    play(go)


def test_late_timer_catches_up_and_long_stall_pauses(play, workout):
    async def go(s):
        await s.start(workout)
        s.seconds(10)
        s.tick(4)
        assert len(s.view.recorder.records) == 14
        s.tick(MAX_CATCH_UP_S + 1)
        assert len(s.view.recorder.records) == 14
        assert s.view.runner.state == State.PAUSED
        assert s.view.pause_btn.text() == "Resume"
        assert "stalled" in s.view.status.text()
        s.view._pause_resume()
        s.seconds(1)
        assert len(s.view.recorder.records) == 15

    play(go)


def test_autosave_every_minute_and_discarded_on_leave(play, workout, monkeypatch):
    async def go(s):
        await s.start(workout)
        s.seconds(AUTOSAVE_INTERVAL_S - 1)
        assert not s.autosaves
        s.seconds(1)
        [path] = s.autosaves
        assert len(json.loads(path.read_text())["records"]) == AUTOSAVE_INTERVAL_S
        monkeypatch.setattr(rv.QMessageBox, "question", lambda *_a: rv.QMessageBox.No)
        s.view._handle_back()
        assert not s.autosaves and not s.results and not s.finished

    play(go)


def test_failed_fit_keeps_the_autosave(play, workout, monkeypatch):
    async def go(s):
        await s.start(workout)
        s.seconds(AUTOSAVE_INTERVAL_S)
        _break_write_fit(monkeypatch)
        s.view._finish()
        assert "FIT export failed" in s.dialogs
        assert len(s.autosaves) == 1
        assert s.results[0]["fit_file"] is None and s.finished[0].fit_path is None

    play(go)


def _break_write_fit(monkeypatch) -> None:
    def boom(**_kw):
        raise OSError("disk full")

    monkeypatch.setattr(rv, "write_fit", boom)


def test_skipping_the_last_step_finishes(play, workout):
    async def go(s):
        await s.start(workout)
        s.seconds(5)
        s.view._skip_step()
        assert s.sounds[-1] == "Tink"
        s.seconds(5)
        assert s.view.recorder.records[-1].step_idx == 1
        s.view._skip_step()
        assert len(s.finished) == 1 and s.sounds[-1] == "Hero"

    play(go)


# ---- sensors --------------------------------------------------------------


def test_connecting_remembers_devices_and_enables_start(play, workout):
    async def go(s):
        s.view.load_workout(workout)
        assert not s.view.start_btn.isEnabled()
        s.view._connect_trainer_clicked()
        assert s.view.connect_trainer_btn.state == "busy"
        s.view._pick_device = None  # a remembered device must not open the picker
        settings.set_trainer("AA", "old name")
        await s.settle()
        assert s.view.connect_trainer_btn.state == "connected"
        assert s.view.start_btn.isEnabled()
        assert settings.get_trainer() == ("AA", "D500")
        assert s.view.status.text() == "Trainer ready · power range 0–800 W."
        assert s.sounds == ["Ping"]
        settings.set_hr_device("BB", "Garmin")
        s.view._connect_hr_clicked()
        await s.settle()
        assert s.view.connect_hr_btn.state == "connected"
        assert s.view.status.text() == "HR connected."

    play(go)


def test_no_devices_and_failed_connect_are_reported(play, workout):
    async def go(s):
        s.view.load_workout(workout)
        s.trainer.devices, s.hr.devices = [], []
        await s.connect()
        assert s.dialogs == ["No trainers", "No HR devices"]
        assert s.view.connect_trainer_btn.state == s.view.connect_hr_btn.state == "idle"
        s.trainer.devices, s.hr.devices = [D500], [GARMIN]
        s.trainer.fail = s.hr.fail = RuntimeError("nope")
        await s.connect()
        assert s.dialogs[2:] == ["Connect failed", "HR connect failed"]
        assert not s.view.start_btn.isEnabled()

    play(go)


def test_auto_connect_joins_remembered_devices_without_dialogs(play, workout):
    async def go(s):
        settings.set_auto_connect(True)
        settings.set_trainer("AA", "D500")
        settings.set_hr_device("ZZ", "Not here")
        s.view.load_workout(workout)
        assert s.view.connect_trainer_btn.state == s.view.connect_hr_btn.state == "busy"
        await s.settle()
        assert s.view.connect_trainer_btn.state == "connected"
        assert s.view.connect_hr_btn.state == "idle"
        assert s.view.status.text() == "Remembered HR sensor not found · click Connect HR."
        assert not s.dialogs

    play(go)


def test_drop_during_countdown_cancels_it(play, workout):
    async def go(s):
        settings.set_countdown_s(10)
        s.view.load_workout(workout)
        await s.connect()
        s.view._start()
        assert s.view._in_countdown
        s.trainer.drop()
        assert not s.view._in_countdown and s.view.runner.state == State.IDLE
        assert not s.view.start_btn.isEnabled()
        assert s.view.status.text().startswith("Trainer disconnected")

    play(go)


def test_drop_mid_ride_keeps_recording_and_resends_target(play, workout):
    async def go(s):
        await s.start(workout)
        s.seconds(5)
        await s.settle()
        s.trainer.drop()
        s.hr.drop()
        assert s.view.t_power._value == "—" and s.view.connect_trainer_btn.state == "idle"
        s.seconds(3, power=None, hr=None)
        assert s.view.recorder.records[-1].power_w is None and s.view.recorder.records[-1].hr_bpm is None
        await s.connect()
        assert s.trainer.sent == [200]
        s.view._connect_trainer_clicked()
        await s.settle()
        assert s.view.status.text() == "Trainer reconnected · ERG target restored."
        s.seconds(1)
        await s.settle()
        assert s.trainer.sent == [200, 200]

    play(go)
