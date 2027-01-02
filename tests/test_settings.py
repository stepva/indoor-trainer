from __future__ import annotations

from pathlib import Path

from trainer import settings


def test_tests_never_use_the_real_settings(tmp_path):
    path = settings._store().fileName()
    assert Path(path).is_relative_to(tmp_path)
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


def test_data_folders_default_to_documents():
    docs = settings._data_dir(Path.home() / "Documents")
    assert settings.get_rides_dir() == docs / "Rides"
    assert settings.get_workouts_dir() == docs / "Workouts"


def test_folder_from_before_the_rename_is_kept(tmp_path):
    new, old = tmp_path / "Cranker", tmp_path / "Indoor Trainer"
    assert settings._data_dir(tmp_path) == new
    old.mkdir()
    assert settings._data_dir(tmp_path) == old
    new.mkdir()
    assert settings._data_dir(tmp_path) == new


def test_legacy_folders_with_files_are_kept(tmp_path):
    rides, workouts = tmp_path / "rides", tmp_path / "workouts"
    rides.mkdir()
    (rides / "20261201-120000__ride.fit").write_bytes(b"x")
    workouts.mkdir()
    (workouts / ".DS_Store").write_bytes(b"x")  # hidden files don't count as data
    settings.migrate_legacy_dirs(rides, workouts)
    assert settings.get_rides_dir() == rides
    assert settings.get_workouts_dir() == settings.DEFAULT_WORKOUTS_DIR


def test_legacy_migration_leaves_a_chosen_folder_alone(tmp_path):
    rides = tmp_path / "rides"
    rides.mkdir()
    (rides / "results.json").write_text("[]")
    chosen = tmp_path / "elsewhere"
    settings.set_rides_dir(chosen)
    settings.migrate_legacy_dirs(rides, tmp_path / "missing")
    assert settings.get_rides_dir() == chosen


def test_legacy_migration_runs_once_so_reset_sticks(tmp_path):
    rides = tmp_path / "rides"
    rides.mkdir()
    (rides / "results.json").write_text("[]")
    settings.migrate_legacy_dirs(rides, tmp_path / "missing")
    assert settings.get_rides_dir() == rides
    settings.set_rides_dir(None)
    settings.reset_all()
    settings.migrate_legacy_dirs(rides, tmp_path / "missing")
    assert settings.get_rides_dir() == settings.DEFAULT_RIDES_DIR


def test_packaged_builds_skip_legacy_migration(tmp_path, monkeypatch):
    rides = tmp_path / "rides"
    rides.mkdir()
    (rides / "results.json").write_text("[]")
    monkeypatch.setattr(settings.sys, "frozen", True, raising=False)
    settings.migrate_legacy_dirs(rides, tmp_path / "missing")
    assert settings.get_rides_dir() == settings.DEFAULT_RIDES_DIR
