"""The coach skill's ride script, on made-up rides."""

from __future__ import annotations

import importlib.util
import logging
import sys
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import pytest
from helpers import make_records

from trainer import settings
from trainer.recording.fit_writer import write_fit
from trainer.recording.results import ResultsLog, summarize
from trainer.workout.model import Workout

SCRIPT = Path(__file__).resolve().parents[1] / ".opencode/skills/coach/scripts/rides.py"
spec = importlib.util.spec_from_file_location("coach_rides", SCRIPT)
coach = importlib.util.module_from_spec(spec)
sys.modules["coach_rides"] = coach
spec.loader.exec_module(coach)


@pytest.fixture
def rides(tmp_path):
    settings.set_rides_dir(tmp_path)
    settings.set_workouts_dir(tmp_path / "workouts")
    settings.set_ftp(200)
    log = ResultsLog(tmp_path / "results.json")

    def add(day: int, name: str, records, ftp: int | None) -> None:
        start = datetime(2026, 12, day, 18).timestamp()
        fit = tmp_path / f"202612{day:02d}-180000__{name}.fit"
        write_fit(out_path=fit, workout=Workout(name=name), started_at_unix=start, records=records, ftp_w=ftp)
        result = summarize(name, start, records, ftp_w=ftp)
        result.fit_file = fit.name
        log.append(result)

    add(1, "old", make_records([100] * 400, hr=None), None)
    add(16, "two-laps", make_records([150] * 700 + [100] * 100, step_idx=[0] * 700 + [1] * 100), 250)
    yield tmp_path
    logging.disable(logging.NOTSET)


def run(capsys, *args: str) -> tuple[int, str]:
    code = coach.main(["rides.py", *args])
    return code, capsys.readouterr().out


def test_commands_change_nothing(rides, capsys):
    before = {p.name: p.read_bytes() for p in rides.iterdir() if p.is_file()}
    for args in (["list"], ["show"], ["trend"]):
        assert run(capsys, *args)[0] == 0
    assert {p.name: p.read_bytes() for p in rides.iterdir() if p.is_file()} == before


def test_guessed_ftp_is_marked(rides, capsys):
    _, out = run(capsys, "list")
    newest, oldest = out.splitlines()[-2:]
    assert "two-laps" in newest and "~" not in newest
    assert "old" in oldest and "~0.50" in oldest


def test_show_picks_a_ride_and_splits_laps(rides, capsys):
    _, latest = run(capsys, "show")
    assert "FTP used: 250 W" in latest and len(latest.split("drift\n")[1].splitlines()) == 3
    code, out = run(capsys, "show", "2026-12-01")
    assert code == 0 and "FTP used: ~200 W" in out and "Heart rate not recorded" in out
    code, out = run(capsys, "show", "202612")
    assert code == 1 and "2 rides match" in out


def test_trend_shows_empty_weeks(rides, capsys):
    coach.cmd_trend(coach.find_results(rides), rides, 3, date(2026, 12, 18))
    rows = capsys.readouterr().out.splitlines()[2:]
    assert [r.split()[:2] for r in rows] == [["2026-11-30", "1"], ["2026-12-07", "0"], ["2026-12-14", "1"]]


def test_drift_needs_a_long_lap_with_heart_rate():
    lap = make_records([150] * 1320, hr=140)
    assert coach.hr_drift_pct(lap) == pytest.approx(0)
    rising = [replace(r, hr_bpm=140 if i < 720 else 154) for i, r in enumerate(lap)]
    assert coach.hr_drift_pct(rising) == pytest.approx(9.09, abs=0.01)
    assert coach.hr_drift_pct(lap[:500]) is None
    assert coach.hr_drift_pct([replace(r, power_w=100 + i // 20) for i, r in enumerate(lap)]) is None
    assert coach.hr_drift_pct([replace(r, hr_bpm=None) for r in lap]) is None
