from __future__ import annotations

from pathlib import Path

from trainer import settings


def test_tests_never_use_the_real_settings(tmp_path):
    path = settings._store().fileName()
    assert path.startswith(str(tmp_path))
    assert "Library/Preferences" not in path


def test_settings_round_trip_in_isolated_file():
    settings.set_ftp(274)
    settings.set_trainer("AAAA-1111", "D500")
    assert settings.get_ftp() == 274
    assert settings.get_trainer() == ("AAAA-1111", "D500")
    assert Path(settings._store().fileName()).exists()


def test_settings_start_from_defaults_each_test():
    assert settings.get_ftp() == settings.DEFAULT_FTP_W
    assert settings.get_trainer() is None


def test_offscreen_runs_get_a_throwaway_store(monkeypatch):
    monkeypatch.delenv(settings.SETTINGS_DIR_ENV)
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    path = settings._store().fileName()
    assert "indoor-trainer-settings-" in path
    assert "Library/Preferences" not in path
