from __future__ import annotations

import json
from dataclasses import asdict

from helpers import make_records

from trainer.recording.autosave import autosave_path, clear_autosave, recover_autosaves, write_autosave
from trainer.recording.results import ResultsLog, RideResult, ftp_from_fit

START = 1_765_000_000.0


def test_autosave_name_is_hidden(tmp_path):
    p = autosave_path(tmp_path, "4x8 Threshold", START)
    assert p.name.startswith(".autosave__") and p.name.endswith("__4x8-threshold.json")


def test_write_then_clear(tmp_path):
    p = autosave_path(tmp_path, "Ride", START)
    write_autosave(p, workout_name="Ride", ftp_w=200, started_at_unix=START, records=make_records([100]))
    assert json.loads(p.read_text())["ftp_w"] == 200
    assert not p.with_suffix(".tmp").exists()
    clear_autosave(p)
    clear_autosave(p)
    assert list(tmp_path.iterdir()) == []


def test_recover_builds_fit_and_result(tmp_path):
    records = make_records([300] * 90)
    p = autosave_path(tmp_path, "Ramp Test", START)
    write_autosave(
        p, workout_name="Ramp Test", ftp_w=250, ftp_test=True, started_at_unix=START, records=records
    )
    log = ResultsLog(tmp_path / "results.json")

    [fit] = recover_autosaves(tmp_path, log)
    assert fit.exists() and not p.exists()
    assert ftp_from_fit(fit) == 250
    [r] = log.load()
    assert (r.workout_name, r.fit_file, r.ftp_w, r.ftp_estimate_w) == ("Ramp Test", fit.name, 250, 225)
    assert recover_autosaves(tmp_path, log) == []


def test_recover_does_not_duplicate_result(tmp_path):
    records = make_records([200] * 10)
    p = autosave_path(tmp_path, "Ride", START)
    log = ResultsLog(tmp_path / "results.json")
    for _ in range(2):  # e.g. a crash during recovery before the autosave was cleared
        write_autosave(p, workout_name="Ride", ftp_w=None, started_at_unix=START, records=records)
        recover_autosaves(tmp_path, log)
    assert len(log.load()) == 1


def test_empty_autosave_is_discarded(tmp_path):
    p = autosave_path(tmp_path, "Ride", START)
    write_autosave(p, workout_name="Ride", ftp_w=None, started_at_unix=START, records=[])
    log = ResultsLog(tmp_path / "results.json")
    assert recover_autosaves(tmp_path, log) == []
    assert not p.exists() and log.load() == []


def test_corrupt_autosave_is_left_alone(tmp_path):
    p = tmp_path / ".autosave__20251206-120000__ride.json"
    p.write_text("{truncated")
    assert recover_autosaves(tmp_path, ResultsLog(tmp_path / "results.json")) == []
    assert p.exists()


def test_results_log_loads_old_entries_without_new_fields(tmp_path):
    path = tmp_path / "results.json"
    old = asdict(RideResult(START, "Old", 60, 500.0, 150, 130, 160, None))
    del old["fit_file"], old["ftp_w"]
    path.write_text(json.dumps([old, {"bogus": True}]))
    [r] = ResultsLog(path).load()
    assert r.workout_name == "Old" and r.fit_file is None and r.ftp_w is None


def test_results_log_append_sorts_and_remove(tmp_path):
    log = ResultsLog(tmp_path / "sub" / "results.json")
    late = RideResult(START + 10, "B", 60, 0.0, None, None, None, None, fit_file="b.fit")
    early = RideResult(START, "A", 60, 0.0, None, None, None, None, fit_file="a.fit")
    log.append(late)
    log.append(early)
    assert [r.workout_name for r in log.load()] == ["A", "B"]
    log.remove(early)
    assert log.load() == [late]


def test_results_log_tolerates_missing_or_corrupt_file(tmp_path):
    path = tmp_path / "results.json"
    assert ResultsLog(path).load() == []
    path.write_text("nope")
    assert ResultsLog(path).load() == []
