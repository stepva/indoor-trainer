from __future__ import annotations

import pytest
from helpers import make_records

from trainer.recording.results import (
    RideResult,
    best_rolling_power_w,
    is_ftp_test_name,
    summarize,
    workout_history,
)
from trainer.ui.summary_view import (
    _match_laps_to_steps,
    _normalized_power,
    apply_plan_targets,
    compute_stats,
)
from trainer.workout.model import Step, Workout


def test_np_needs_30_seconds():
    assert _normalized_power([200.0] * 29) is None


def test_np_of_constant_power_is_that_power():
    assert _normalized_power([250.0] * 600) == 250


def test_np_exceeds_average_for_variable_power():
    powers = ([400.0] * 60 + [100.0] * 60) * 10
    assert _normalized_power(powers) > sum(powers) / len(powers)


def test_compute_stats_constant_hour_at_ftp():
    records = make_records([200] * 3600)
    s = compute_stats("Steady", 0.0, records, ftp_w=200)
    assert s.duration_s == 3600
    assert s.avg_power_w == s.normalized_power_w == 200
    assert s.intensity_factor == pytest.approx(1.0)
    assert s.tss == pytest.approx(100.0)
    assert s.work_kj == 720
    assert s.avg_hr_bpm == s.max_hr_bpm == 140
    assert s.distance_km == pytest.approx(28.8)


def test_compute_stats_without_ftp_or_power():
    s = compute_stats("Free", 0.0, make_records([None] * 40, hr=None), ftp_w=None)
    assert s.avg_power_w is None and s.normalized_power_w is None
    assert s.intensity_factor is None and s.tss is None
    assert s.avg_hr_bpm is None and s.avg_cadence_rpm is None


def test_cadence_average_excludes_coasting():
    records = make_records([200] * 10 + [0] * 10)
    assert compute_stats("x", 0.0, records, ftp_w=200).avg_cadence_rpm == 90


def test_best_rolling_power():
    records = make_records([100] * 120 + [300] * 60 + [100] * 120)
    assert best_rolling_power_w(records) == 300
    assert best_rolling_power_w(make_records([300] * 59)) is None


@pytest.mark.parametrize("flag, expected", [(True, 225), (False, None)])
def test_ftp_estimate_from_flag(flag, expected):
    records = make_records([200] * 120 + [300] * 60)
    assert compute_stats("Anything", 0.0, records, 200, ftp_test=flag).ftp_estimate_w == expected
    assert summarize("Anything", 0.0, records, ftp_test=flag).ftp_estimate_w == expected


def test_ftp_estimate_falls_back_to_name():
    records = make_records([300] * 60)
    assert is_ftp_test_name("FTP Ramp Test")
    assert compute_stats("Ramp test", 0.0, records, 200).ftp_estimate_w == 225
    assert compute_stats("Endurance", 0.0, records, 200).ftp_estimate_w is None


def test_match_laps_all_ridden():
    assert _match_laps_to_steps([300, 60, 300], [300, 60, 300]) == [0, 1, 2]


def test_match_laps_single_skip():
    # Step 1 cut short; the rest of the plan was ridden.
    assert _match_laps_to_steps([300, 20, 300, 120], [300, 60, 300, 120]) == [0, 1, 2, 3]


def test_match_laps_jump_to_cooldown():
    assert _match_laps_to_steps([300, 100, 120], [300, 60, 300, 300, 300, 120]) == [0, 1, 5]


def test_match_laps_more_laps_than_steps():
    assert _match_laps_to_steps([60, 60, 60], [60]) == [0, None, None]


def test_apply_plan_targets_replays_steps():
    w = Workout(
        steps=[
            Step(kind="steady", duration_s=5, target_pct=50),
            Step(kind="free", duration_s=5, target_pct=None),
            Step(kind="ramp", duration_s=5, target_pct=None, ramp_from_pct=100, ramp_to_pct=150),
        ]
    )
    records = make_records([150] * 15, step_idx=[0] * 5 + [1] * 5 + [2] * 5)
    apply_plan_targets(records, w, ftp=200)
    assert [r.target_w for r in records] == [100] * 5 + [None] * 5 + [200, 220, 240, 260, 280]


def test_apply_plan_targets_keeps_existing_targets():
    records = make_records([150] * 5)
    records[0].target_w = 123
    apply_plan_targets(records, Workout(steps=[Step(duration_s=5, target_pct=50)]), ftp=200)
    assert [r.target_w for r in records] == [123, None, None, None, None]


def test_workout_history_counts_only_completed_rides():
    def ride(name, start, dur):
        return RideResult(start, name, dur, 0.0, None, None, None, None)

    results = [
        ride("A", 100, 3600),
        ride("A", 300, 1000),  # abandoned: < 50% of plan
        ride("A", 200, 1800),
        ride("Gone", 400, 3600),  # not in the library
    ]
    assert workout_history(results, {"A": 3600}) == {"A": (2, 200)}


def test_power_trace_downsamples_to_chunk_averages():
    from trainer.recording.results import power_trace

    trace = power_trace(make_records([100] * 60 + [300] * 60), points=4)
    assert trace == [100, 100, 300, 300]


def test_power_trace_short_ride_and_gaps():
    from trainer.recording.results import power_trace

    records = make_records([200, 200, 200])
    records[1].power_w = None
    assert power_trace(records, points=60) == [200, 0, 200]
    assert power_trace(make_records([None] * 10)) == []
    assert power_trace([]) == []


def test_summarize_includes_power_trace():
    result = summarize("Ride", 0.0, make_records([150] * 600))
    assert result.power_trace == [150] * 60
