from __future__ import annotations

import re
import sys
from pathlib import Path
from types import SimpleNamespace

from trainer.ui import ride_view, widgets


def test_windows_sound_is_played_async(monkeypatch):
    played = []
    fake = SimpleNamespace(
        SND_FILENAME=1,
        SND_ASYNC=2,
        SND_NODEFAULT=4,
        PlaySound=lambda path, flags: played.append((path, flags)),
    )
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "winsound", fake)
    monkeypatch.setenv("SYSTEMROOT", "/win")

    widgets.play_system_sound("Glass")
    assert played == [(str(Path("/win/Media/chimes.wav")), 7)]


def test_every_ride_sound_has_a_windows_equivalent():
    used = set(
        re.findall(r'play_system_sound\("(\w+)"\)', Path(ride_view.__file__).read_text(encoding="utf-8"))
    )
    assert used
    assert used <= widgets._WINDOWS_SOUNDS.keys()
