"""Keep riding: carrying on past the end of a workout instead of finishing."""

from __future__ import annotations

import asyncio
import copy
import json
import time

import pytest
from helpers import make_records

from trainer.recording.autosave import autosave_path, recover_autosaves, write_autosave
from trainer.recording.fit_writer import write_fit
from trainer.recording.results import (
    ResultsLog,
    RideResult,
    _records_from_fit,
    plan_end_s,
    workout_history,
)
from trainer.ui import ride_view as rv
from trainer.ui.summary_view import apply_plan_targets
from trainer.workout.model import Step, Workout
from trainer.workout.runner import (
    BIAS_MIN_TARGET_W,
    KEEP_RIDING_CHUNK_S,
    KEEP_RIDING_MAX_PCT,
    State,
    WorkoutRunner,
)

FTP = 200


def steady(duration_s: int, pct: float, label: str = "") -> Step:
    return Step(kind="steady", duration_s=duration_s, target_pct=pct, label=label)


@pytest.fixture
def two_steps() -> Workout:
    return Workout(name="Short", steps=[steady(5, 100, "Main"), steady(4, 50, "Cooldown")])


# ---- runner ---------------------------------------------------------------


def ride(workout, fn):
    async def noop(_w: int) -> None:
        pass

    async def body():
        runner = WorkoutRunner(workout, noop, FTP)
        runner.start()
        fn(runner)
        await asyncio.sleep(0)

    asyncio.run(body())


def ticks(runner, n):
    return [runner.tick() for _ in range(n)]


def test_off_by_default_and_workout_still_ends(two_steps):
    def go(r):
        assert r.keep_riding is False
        ticks(r, 9)
        assert r.tick().finished

    ride(two_steps, go)


def test_extra_block_starts_at_cooldown_watts_and_keeps_growing(two_steps):
    before = copy.deepcopy(two_steps)

    def go(r):
        r.keep_riding = True
        ticks(r, 9)
        assert not r.in_extra
        first = r.tick()
        assert first.step_changed and not first.finished and first.target_w == 100
        assert r.in_extra and r.step_idx == r.planned_steps == 2
        assert r.current_step.duration_s == KEEP_RIDING_CHUNK_S
        later = ticks(r, KEEP_RIDING_CHUNK_S)
        # Growing is not a new block: no chime, no new lap.
        assert not any(t.step_changed or t.finished for t in later)
        assert r.step_idx == 2 and r.current_step.duration_s == 2 * KEEP_RIDING_CHUNK_S
        assert r.elapsed_s == 9 + KEEP_RIDING_CHUNK_S + 1

    ride(two_steps, go)
    assert two_steps == before  # the saved workout is never touched


def test_extra_block_holds_the_end_of_a_ramp():
    w = Workout(steps=[Step(kind="ramp", duration_s=10, target_pct=None, ramp_from_pct=60, ramp_to_pct=40)])

    def go(r):
        r.keep_riding = True
        ticks(r, 10)
        assert r.tick().target_w == 80
        assert ticks(r, 30)[-1].target_w == 80

    ride(w, go)


def test_extra_block_after_free_ride_has_no_target():
    def go(r):
        r.keep_riding = True
        ticks(r, 5)
        assert r.in_extra and r.current_step.kind == "free"
        assert r.nudge_extra_target(5) is None

    ride(Workout(steps=[Step(kind="free", duration_s=4, target_pct=None)]), go)


def test_bias_carries_into_the_extra_target(two_steps):
    def go(r):
        r.keep_riding = True
        r.set_bias(15)
        ticks(r, 9)
        assert r.tick().target_w == 115
        assert r.bias_w == 0

    ride(two_steps, go)


def test_nudge_is_not_limited_like_bias_but_has_bounds(two_steps):
    def go(r):
        assert r.nudge_extra_target(5) is None  # still on the plan
        r.keep_riding = True
        ticks(r, 10)
        for _ in range(30):
            r.nudge_extra_target(5)
        assert r.tick().target_w == 250  # 150 W above the cooldown
        assert r.nudge_extra_target(10_000) == FTP * KEEP_RIDING_MAX_PCT // 100
        assert r.nudge_extra_target(-10_000) == BIAS_MIN_TARGET_W

    ride(two_steps, go)


@pytest.mark.parametrize("ftp", [137, 246, 274, 333])
def test_nudge_moves_by_exact_watts(two_steps, ftp):
    def go(r):
        r.ftp = ftp
        r.keep_riding = True
        ticks(r, 10)
        start = r.last_target_w
        for i in range(1, 15):
            assert r.nudge_extra_target(5) == start + 5 * i
            assert r.tick().target_w == start + 5 * i

    ride(two_steps, go)


def test_turning_off_ends_when_the_current_chunk_runs_out(two_steps):
    def go(r):
        r.keep_riding = True
        ticks(r, 9 + 100)
        r.keep_riding = False
        rest = ticks(r, KEEP_RIDING_CHUNK_S - 100)
        assert not any(t.finished for t in rest)
        assert r.tick().finished

    ride(two_steps, go)


def test_skip_on_last_step_starts_extra_and_extra_cannot_be_skipped(two_steps):
    def go(r):
        r.keep_riding = True
        r.skip_to_last_step()
        assert r.skip_step() is True
        assert r.in_extra and r.elapsed_s == 9
        assert r.skip_step() is False
        assert r.in_extra and r.state == State.RUNNING

    ride(two_steps, go)


def test_cooldown_from_extra_rides_the_planned_one_again_and_ends(two_steps):
    def go(r):
        r.keep_riding = True
        ticks(r, 9 + 60)
        r.nudge_extra_target(80)
        assert r.skip_to_last_step() is True
        assert not r.in_extra and r.keep_riding is False
        assert r.elapsed_s == 9 + 60
        rest = ticks(r, 4)
        assert [t.target_w for t in rest] == [100] * 4
        assert r.tick().finished

    ride(two_steps, go)


def test_can_keep_riding_again_after_the_second_cooldown(two_steps):
    def go(r):
        r.keep_riding = True
        ticks(r, 20)
        r.skip_to_last_step()
        r.keep_riding = True
        ticks(r, 5)
        assert r.in_extra and r.step_idx == 4

    ride(two_steps, go)


# ---- recording ------------------------------------------------------------


def test_plan_end_s():
    records = make_records([100] * 10, step_idx=[0] * 4 + [1] * 3 + [2] * 3)
    assert plan_end_s(records, 2) == 7
    assert plan_end_s(records, 3) is None


def test_extra_time_does_not_complete_a_plan():
    r = RideResult(1.0, "A", 5000, 0.0, None, None, None, None, plan_end_s=600)
    assert workout_history([r], {"A": 3600}) == {}


def test_recovered_ride_knows_when_the_plan_ended(tmp_path):
    p = autosave_path(tmp_path, "Ride", 1_765_000_000.0)
    write_autosave(
        p,
        workout_name="Ride",
        ftp_w=FTP,
        started_at_unix=1_765_000_000.0,
        records=make_records([100] * 90),
        plan_end_s=60,
    )
    log = ResultsLog(tmp_path / "results.json")
    recover_autosaves(tmp_path, log)
    assert log.load()[0].plan_end_s == 60


def test_past_ride_targets_survive_a_skip_plus_extra(tmp_path):
    """Main block cut short, cooldown ridden, then extra time."""
    w = Workout(steps=[steady(60, 100), steady(60, 90), steady(30, 50)])
    idx = [0] * 60 + [1] * 20 + [2] * 30 + [3] * 45
    fit = write_fit(
        out_path=tmp_path / "r.fit",
        workout=w,
        started_at_unix=1_765_000_000.0,
        records=make_records([150] * len(idx), step_idx=idx),
    )
    records, _ = _records_from_fit(fit)
    apply_plan_targets(records, w, FTP, plan_end_s=110)
    assert records[10].target_w == 200
    assert records[70].target_w == 180
    assert records[100].target_w == 100  # the cooldown, not the block before it
    assert all(r.target_w is None for r in records[110:])


# ---- ride screen ----------------------------------------------------------


class FakeFtms:
    connected = True

    async def set_target_power(self, _w: int) -> None: ...

    async def disconnect(self) -> None:
        self.connected = False


class OneSecond:
    """Clock that says one second is due on every tick."""

    def reset(self, _now: float) -> None: ...

    def due(self, _now: float) -> int:
        return 1


class Rider:
    """Drives a real RideView one second at a time."""

    def __init__(self, tmp_path, workout: Workout) -> None:
        self.finished: list = []
        self.view = rv.RideView(tmp_path, on_back=lambda: None, on_finished=self.finished.append)
        self.view.ftms = FakeFtms()
        self.view._clock = OneSecond()
        self.view._maybe_auto_connect = lambda: None
        self.view.load_workout(workout)
        self.view._begin_workout()
        self.view._timer.stop()

    def seconds(self, n: int, power: int = 120) -> None:
        for _ in range(n):
            if self.finished:
                return
            self.view._last_bike_at = time.monotonic()
            self.view.recorder.last_power = power
            self.view.recorder.last_cadence = 85 if power else 0
            self.view._tick()


@pytest.fixture
def screen(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(rv, "play_system_sound", lambda _name: None)

    def run(workout, fn):
        async def body():
            rider = Rider(tmp_path, workout)
            fn(rider, rider.view)
            await asyncio.sleep(0)

        asyncio.run(body())
        app.processEvents()
        return json.loads((tmp_path / "results.json").read_text())

    return run


@pytest.fixture
def hour() -> Workout:
    return Workout(name="Hour", steps=[steady(300, 80, "Main"), steady(300, 50, "Cooldown")])


def test_ending_notice_shows_for_the_last_two_minutes(screen, hour):
    def go(rider, v):
        rider.seconds(300 + 179)
        assert v.ending_notice.text() == ""
        rider.seconds(1)
        assert v.ending_notice.text() == "Ends in 2:00 · K to keep riding"
        rider.seconds(60)
        assert v.ending_notice.text().startswith("Ends in 1:00")
        v._toggle_keep_riding()
        assert v.ending_notice.text() == "" and v.runner.keep_riding
        v._toggle_keep_riding()
        assert v.ending_notice.text().startswith("Ends in 1:00")
        rider.seconds(61)
        assert rider.finished

    [result] = screen(hour, go)
    assert result["duration_s"] == 601 and result["plan_end_s"] is None


def test_ride_on_adjust_and_finish(screen, hour):
    def go(rider, v):
        v._toggle_keep_riding()
        rider.seconds(600)
        assert v.t_block._label == "BLOCK LEFT"
        rider.seconds(61)
        assert not rider.finished
        assert v.t_block._label == "EXTRA TIME" and v.t_block._value == "1:01"
        assert not v.lap_btn.isEnabled() and v.finish_btn.isEnabled()
        v._adjust_bias(+5)
        assert v.t_power._unit == "watts"
        assert "105 W" in v.step_caption.text()
        assert v.workout_bar._total_s == 1200
        v._toggle_keep_riding()
        assert v.t_block._label == "BLOCK LEFT" and v.t_block._value == "8:59"
        v._finish()

    [result] = screen(hour, go)
    assert result["plan_end_s"] == 600 and result["duration_s"] == 661


def test_cooldown_from_extra_turns_the_toggle_off(screen, hour):
    def go(rider, v):
        v._toggle_keep_riding()
        rider.seconds(700)
        v._skip_to_cooldown()
        assert not v.keep_riding_toggle.isChecked()
        assert v.lap_btn.isEnabled()
        assert v.t_block._label == "BLOCK LEFT"
        rider.seconds(301)
        assert rider.finished

    [result] = screen(hour, go)
    assert result["plan_end_s"] == 600 and result["duration_s"] == 1001


def test_walking_away_finishes_and_drops_the_idle_tail(screen, hour):
    def go(rider, v):
        v._toggle_keep_riding()
        rider.seconds(660)
        rider.seconds(rv.IDLE_FINISH_S - 1, power=0)
        assert not rider.finished and "No pedalling" in v.status.text()
        rider.seconds(1, power=0)
        assert rider.finished

    [result] = screen(hour, go)
    assert result["duration_s"] == 660


def test_idle_counter_resets_on_pedalling_and_on_resume(screen, hour):
    def go(rider, v):
        v._toggle_keep_riding()
        rider.seconds(660)
        rider.seconds(250, power=0)
        rider.seconds(1)
        rider.seconds(250, power=0)
        v._pause_resume()
        rider.seconds(1000, power=0)  # paused: nothing counts
        v._pause_resume()
        rider.seconds(250, power=0)
        assert not rider.finished
        v._finish()

    screen(hour, go)


def test_no_idle_finish_during_the_plan(screen, hour):
    def go(rider, v):
        rider.seconds(590, power=0)
        assert not rider.finished
        v._finish()

    screen(hour, go)


def test_each_ride_starts_with_it_off(screen, hour):
    def go(rider, v):
        v._toggle_keep_riding()
        rider.seconds(610)
        v._finish()
        assert not v.keep_riding_toggle.isEnabled()
        v.load_workout(hour)
        assert not v.keep_riding_toggle.isChecked() and v.keep_riding_toggle.isEnabled()
        assert v.runner.keep_riding is False
        assert v.workout_bar._total_s == 600 and v.t_block._label == "BLOCK LEFT"

    screen(hour, go)
