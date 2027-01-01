"""scripts/import_zwift.py, on made-up rides."""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import pytest
from fit_tool.field import Field
from helpers import make_records

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import import_zwift

from trainer.recording.fit_writer import write_fit
from trainer.recording.results import ResultsLog, _records_from_fit, backfill_from_fit_dir
from trainer.workout.model import Workout

START = 1_770_000_000.0


@pytest.fixture
def folders(tmp_path, monkeypatch):
    # The script patches fit_tool; put the original back afterwards.
    monkeypatch.setattr(Field, "read_strings_from_bytes", Field.read_strings_from_bytes)
    zwift, rides = tmp_path / "zwift", tmp_path / "rides"
    zwift.mkdir()
    rides.mkdir()

    def add(name: str, records, start: float = START) -> None:
        write_fit(out_path=zwift / name, workout=Workout(name="x"), started_at_unix=start, records=records)

    long = make_records([150] * 400, hr=0, step_idx=[0] * 200 + [1] * 200)
    add("ride.fit", [replace(r, t_s=r.t_s + (1000 if r.t_s > 300 else 0)) for r in long])
    add("short.fit", make_records([150] * 60), START + 5000)
    add("inProgressActivity.fit", long, START + 9000)
    (zwift / "broken.fit").write_bytes(b"not a fit file")
    return zwift, rides


def test_preview_changes_nothing(folders, capsys):
    zwift, rides = folders
    assert import_zwift.run(zwift, rides, write=False) == 1
    assert not list(rides.iterdir())
    out = capsys.readouterr().out
    assert "1 to import, 0 already there, 3 skipped" in out


def test_import_closes_pauses_and_can_be_repeated(folders):
    zwift, rides = folders
    before = {p.name: p.read_bytes() for p in zwift.iterdir()}
    log = ResultsLog(rides / "results.json")
    assert import_zwift.run(zwift, rides, write=True) == 1
    [result] = log.load()
    assert result.workout_name == "Zwift ride" and result.started_at_unix == pytest.approx(START, abs=2)
    assert result.duration_s == 400  # without the 1000 s pause
    assert result.avg_power_w == 150 and result.avg_hr_bpm is None

    records, _ = _records_from_fit(rides / result.fit_file)
    assert len(records) == 400 and records[-1].t_s == 399
    assert {r.step_idx for r in records} == {0, 1}

    assert import_zwift.run(zwift, rides, write=True) == 0
    assert backfill_from_fit_dir(log, rides) == 0  # what the app does at startup
    assert len(log.load()) == 1
    assert {p.name: p.read_bytes() for p in zwift.iterdir()} == before


def test_junk_after_text_is_tolerated():
    field = type("F", (), {})()
    import_zwift._read_strings(field, b"Zwift\0\xa8\xff\0")
    assert field.encoded_values[0] == "Zwift"
