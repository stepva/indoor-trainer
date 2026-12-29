from __future__ import annotations

import sys
from pathlib import Path

import pytest

from trainer.ui import widgets


@pytest.mark.parametrize(
    ("platform", "command"),
    [
        ("darwin", ["open", "-R", str(Path("/rides/my ride.fit"))]),
        ("win32", f'explorer /select,"{Path("/rides/my ride.fit")}"'),
    ],
)
def test_reveal_command(monkeypatch, platform, command):
    calls = []
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(widgets.subprocess, "Popen", calls.append)
    widgets.reveal_file(Path("/rides/my ride.fit"))
    assert calls == [command]


def test_reveal_failure_does_not_raise(monkeypatch):
    def fail(_cmd):
        raise FileNotFoundError

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(widgets.subprocess, "Popen", fail)
    widgets.reveal_file(Path("ride.fit"))
