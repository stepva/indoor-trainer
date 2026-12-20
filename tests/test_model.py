from __future__ import annotations

import pytest

from trainer.workout.model import FORMAT_VERSION, Step, Workout


def test_steady_target_is_constant():
    s = Step(kind="steady", duration_s=60, target_pct=88)
    assert s.watts_at(0, 250) == s.watts_at(59, 250) == 220


def test_ramp_interpolates_and_clamps():
    s = Step(kind="ramp", duration_s=100, target_pct=None, ramp_from_pct=50, ramp_to_pct=100)
    assert s.watts_at(0, 200) == 100
    assert s.watts_at(50, 200) == 150
    assert s.watts_at(100, 200) == 200
    assert s.watts_at(500, 200) == 200
    assert s.watts_at(-5, 200) == 100


def test_free_step_has_no_target():
    s = Step(kind="free", duration_s=60, target_pct=None)
    assert not s.is_erg()
    assert s.watts_at(10, 300) == 0


def test_watts_round_to_nearest():
    assert Step(target_pct=33).watts_at(0, 205) == 68  # 67.65


def test_round_trip(workout):
    workout.created_at = 1_700_000_000.0
    workout.description = "Something to do"
    d = workout.to_dict()
    assert d["format"] == FORMAT_VERSION
    assert Workout.from_dict(d) == workout


def test_optional_fields_only_written_when_set(workout):
    d = workout.to_dict()
    assert "ftp_test" not in d
    assert "created_at" not in d
    assert "description" not in d
    workout.ftp_test = True
    assert workout.to_dict()["ftp_test"] is True


@pytest.mark.parametrize("fmt", [None, 1, 3])
def test_rejects_other_formats(fmt):
    d = {"name": "Old", "steps": []}
    if fmt is not None:
        d["format"] = fmt
    with pytest.raises(ValueError):
        Workout.from_dict(d)


def test_ignores_unknown_top_level_keys():
    w = Workout.from_dict({"format": FORMAT_VERSION, "name": "X", "steps": [], "colour": "red"})
    assert w.name == "X"


def test_total_duration(workout):
    assert workout.total_duration_s == 22
