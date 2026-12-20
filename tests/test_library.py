from __future__ import annotations

import json
import time

import pytest

from trainer.workout import library as library_mod
from trainer.workout.library import WorkoutLibrary, _slug
from trainer.workout.model import Step, Workout


@pytest.fixture
def lib(tmp_path):
    return WorkoutLibrary(tmp_path / "workouts")


@pytest.mark.parametrize(
    "name, slug",
    [("4x8 Threshold", "4x8-threshold"), ("  Sweet  Spot!! ", "sweet-spot"), ("!!!", "workout")],
)
def test_slug(name, slug):
    assert _slug(name) == slug


def test_save_and_list(lib, workout):
    p = lib.save(workout)
    assert p.name == "test-intervals.json"
    loaded = lib.list()
    assert loaded == [workout]
    assert lib.skipped == []


def test_save_fills_created_at(lib):
    before = time.time()
    w = Workout(name="New", steps=[Step()])
    lib.save(w)
    assert before <= w.created_at <= time.time()


def test_resave_keeps_created_at(lib):
    lib.save(Workout(name="Keep", steps=[Step()], created_at=1000.0))
    edited = Workout(name="Keep", steps=[Step(duration_s=120)])  # as from the builder
    lib.save(edited)
    assert lib.list()[0].created_at == 1000.0


def test_rename_deletes_old_file_and_keeps_created_at(lib):
    lib.save(Workout(name="Old Name", steps=[Step()], created_at=1000.0))
    lib.save(Workout(name="New Name", steps=[Step()]), old_name="Old Name")
    assert sorted(p.name for p in lib.root.glob("*.json")) == ["new-name.json"]
    assert lib.list()[0].created_at == 1000.0


def test_invalid_files_are_skipped(lib, workout):
    lib.save(workout)
    (lib.root / "old.json").write_text(json.dumps({"name": "Old", "steps": []}))
    (lib.root / "broken.json").write_text("{not json")
    assert [w.name for w in lib.list()] == [workout.name]
    assert sorted(name for name, _ in lib.skipped) == ["broken.json", "old.json"]


def test_delete(lib, workout):
    lib.save(workout)
    lib.delete(workout)
    lib.delete(workout)  # already gone: no error
    assert lib.list() == []


def test_created_at_falls_back_to_file_time(lib, workout):
    lib.path_for(workout).write_text(json.dumps(workout.to_dict()))
    assert lib.created_at(workout) > 0


def test_bundled_examples_are_valid(lib):
    examples = lib.available_examples()
    assert examples
    assert all(w.steps for w in examples)
    assert any(w.ftp_test for w in examples)


def test_bundled_example_files_are_consistent():
    files = sorted(library_mod.EXAMPLES_DIR.glob("*.json"))
    for p in files:
        w = Workout.from_dict(json.loads(p.read_text()))
        assert p.name == f"{_slug(w.name)}.json", p.name
        assert w.description, p.name
        assert w.created_at is None, p.name
        for s in w.steps:
            assert s.duration_s > 0, p.name
            for pct in (s.target_pct, s.ramp_from_pct, s.ramp_to_pct):
                assert pct is None or 30 <= pct <= 200, p.name


def test_available_examples_excludes_imported(lib, tmp_path, monkeypatch):
    ex_dir = tmp_path / "examples"
    ex_dir.mkdir()
    for name in ("One", "Two"):
        w = Workout(name=name, steps=[Step()])
        (ex_dir / f"{_slug(name)}.json").write_text(json.dumps(w.to_dict()))
    monkeypatch.setattr(library_mod, "EXAMPLES_DIR", ex_dir)

    assert [w.name for w in lib.available_examples()] == ["One", "Two"]
    lib.import_examples([w for w in lib.available_examples() if w.name == "One"])
    assert [w.name for w in lib.available_examples()] == ["Two"]
    assert lib.list()[0].created_at is not None


def test_match_workout_by_name_then_slug():
    from trainer.workout.library import match_workout
    from trainer.workout.model import Workout

    ws = [Workout(name="4x8 Threshold"), Workout(name="Pyramid")]
    assert match_workout(ws, "4x8 threshold") is ws[0]
    assert match_workout(ws, "4x8-threshold") is ws[0]  # name recovered from a FIT file name
    assert match_workout(ws, "Gone") is None
