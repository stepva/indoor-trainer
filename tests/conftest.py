from __future__ import annotations

import os

import pytest
from PySide6.QtCore import QSettings

from trainer.workout.model import Step, Workout

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def _isolated_qsettings(tmp_path_factory):
    """Keep every test away from the user's real QSettings."""
    root = tmp_path_factory.mktemp("qsettings")
    for fmt in (QSettings.NativeFormat, QSettings.IniFormat):
        QSettings.setPath(fmt, QSettings.UserScope, str(root))
    QSettings.setDefaultFormat(QSettings.IniFormat)
    yield
    QSettings("indoor-trainer", "indoor-trainer").clear()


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
