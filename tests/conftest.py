from __future__ import annotations

import os

import pytest

from trainer import settings
from trainer.workout.model import Step, Workout

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def _isolated_settings(tmp_path, monkeypatch):
    """Give every test its own settings file, never the user's real settings.

    (QSettings.setPath doesn't redirect the macOS plist; an older version of this fixture
    therefore cleared the user's real settings after every test.)
    """
    monkeypatch.setenv(settings.SETTINGS_DIR_ENV, str(tmp_path / "settings"))
    assert settings._store().fileName().startswith(str(tmp_path)), settings._store().fileName()


@pytest.fixture
def workout() -> Workout:
    return Workout(
        name="Test Intervals",
        steps=[
            Step(kind="ramp", duration_s=10, target_pct=None, ramp_from_pct=50, ramp_to_pct=70),
            Step(kind="steady", duration_s=5, target_pct=100),
            Step(kind="free", duration_s=3, target_pct=None),
            Step(kind="steady", duration_s=4, target_pct=50),
        ],
    )
