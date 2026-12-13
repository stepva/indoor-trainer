from __future__ import annotations

import pytest
from helpers import make_records

from trainer.recording.fit_writer import write_fit
from trainer.recording.results import (
    ResultsLog,
    _records_from_fit,
    backfill_from_fit_dir,
    ftp_from_fit,
)

START = 1_765_000_000.0


@pytest.fixture
def ride(workout):
    # Ridden as planned: 10 s ramp, 5 s steady, 3 s free, 4 s steady.
    step_idx = [0] * 10 + [1] * 5 + [2] * 3 + [3] * 4
    records = make_records([150 + i for i in range(22)], step_idx=step_idx)
    return workout, records


def test_fit_round_trip(tmp_path, ride):
    workout, records = ride
    path = write_fit(
        out_path=tmp_path / "ride.fit",
        workout=workout,
        started_at_unix=START,
        records=records,
        ftp_w=250,
    )
    back, start = _records_from_fit(path)
    assert start == pytest.approx(START + records[0].t_s)
    assert len(back) == len(records)
    assert [r.power_w for r in back] == [r.power_w for r in records]
    assert [r.hr_bpm for r in back] == [r.hr_bpm for r in records]
    assert [r.cadence_rpm for r in back] == [r.cadence_rpm for r in records]
    assert back[-1].distance_m == pytest.approx(records[-1].distance_m, abs=0.1)
    assert ftp_from_fit(path) == 250


def test_fit_laps_follow_steps(tmp_path, ride):
    workout, records = ride
    path = write_fit(out_path=tmp_path / "ride.fit", workout=workout, started_at_unix=START, records=records)
    back, _ = _records_from_fit(path)
    ordinals = sorted({r.step_idx for r in back})
    assert ordinals[:4] == [0, 1, 2, 3]
    # Boundaries between laps match the plan (a boundary record may belong to either lap).
    counts = [sum(1 for r in back if r.step_idx == o) for o in range(4)]
    assert all(abs(c - e) <= 1 for c, e in zip(counts, [10, 5, 3, 4]))


def test_fit_without_ftp(tmp_path, ride):
    workout, records = ride
    path = write_fit(out_path=tmp_path / "ride.fit", workout=workout, started_at_unix=START, records=records)
    assert ftp_from_fit(path) is None


def test_backfill_imports_unknown_fits_once(tmp_path, ride):
    workout, records = ride
    rides = tmp_path / "rides"
    rides.mkdir()
    write_fit(
        out_path=rides / "20251206-120000__test-intervals.fit",
        workout=workout,
        started_at_unix=START,
        records=records,
    )
    (rides / "20251207-120000__junk.fit").write_bytes(b"not a fit file")
    log = ResultsLog(rides / "results.json")

    assert backfill_from_fit_dir(log, rides) == 1
    assert backfill_from_fit_dir(log, rides) == 0
    [r] = log.load()
    assert r.workout_name == "test-intervals"
    assert r.fit_file == "20251206-120000__test-intervals.fit"
    assert r.avg_power_w == round(sum(x.power_w for x in records) / len(records))


def test_fit_marked_as_virtual_ride(tmp_path, ride):
    # Strava imports cycling + virtual_activity as a Virtual Ride.
    from fit_tool.fit_file import FitFile
    from fit_tool.profile.messages.lap_message import LapMessage
    from fit_tool.profile.messages.session_message import SessionMessage
    from fit_tool.profile.profile_type import Sport, SubSport

    workout, records = ride
    path = write_fit(out_path=tmp_path / "ride.fit", workout=workout, started_at_unix=START, records=records)
    msgs = [r.message for r in FitFile.from_file(str(path)).records]
    tagged = [m for m in msgs if isinstance(m, (SessionMessage, LapMessage))]
    assert any(isinstance(m, SessionMessage) for m in tagged)
    for m in tagged:
        assert m.sport == Sport.CYCLING.value
        assert m.sub_sport == SubSport.VIRTUAL_ACTIVITY.value


def test_fill_missing_traces_from_fit(tmp_path, ride):
    import json

    workout, records = ride
    write_fit(out_path=tmp_path / "ride.fit", workout=workout, started_at_unix=START, records=records)
    log = ResultsLog(tmp_path / "results.json")
    # An entry from before power_trace existed, plus one whose FIT is gone.
    (tmp_path / "results.json").write_text(
        json.dumps(
            [
                {
                    "started_at_unix": START,
                    "workout_name": "W",
                    "duration_s": 21,
                    "distance_m": 0.0,
                    "avg_power_w": None,
                    "avg_hr_bpm": None,
                    "best_1min_w": None,
                    "ftp_estimate_w": None,
                    "fit_file": "ride.fit",
                },
                {
                    "started_at_unix": START + 1,
                    "workout_name": "W",
                    "duration_s": 21,
                    "distance_m": 0.0,
                    "avg_power_w": None,
                    "avg_hr_bpm": None,
                    "best_1min_w": None,
                    "ftp_estimate_w": None,
                    "fit_file": "missing.fit",
                },
            ]
        )
    )
    assert log.load()[0].power_trace is None
    assert log.fill_missing_traces(tmp_path) == 1
    filled, missing = log.load()
    assert filled.power_trace and len(filled.power_trace) == len(records)
    assert missing.power_trace is None
    assert log.fill_missing_traces(tmp_path) == 0
