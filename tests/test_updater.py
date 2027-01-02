"""Swapping the app for a newer one, with small folders standing in for real apps."""

from __future__ import annotations

import os
import subprocess
import sys
import zipfile

import pytest

from trainer import updater


@pytest.fixture
def apps(tmp_path, monkeypatch):
    """(installed app, new app), and a work folder inside tmp_path."""
    monkeypatch.setattr(updater, "work_dir", lambda: tmp_path / "work")
    monkeypatch.setattr(updater, "RENAME_LIMIT_S", 0.3)
    monkeypatch.setattr(updater, "START_LIMIT_S", 1)
    monkeypatch.setattr(updater, "QUIT_LIMIT_S", 1)
    installed, staged = tmp_path / "apps" / "Trainer.app", tmp_path / "work" / "app" / "Trainer.app"
    for path, text in ((installed, "old"), (staged, "new")):
        path.mkdir(parents=True)
        (path / "content").write_text(text)
    updater._lock().touch()
    return installed, staged


def gone_pid() -> int:
    p = subprocess.Popen([sys.executable, "-c", ""])
    p.wait()
    return p.pid


def content(app) -> str:
    return (app / "content").read_text()


def test_swap(apps):
    installed, staged = apps
    opened = []

    def open_app(app, args):
        opened.append((content(app), args[0]))
        updater.started(["app", *args])()

    assert updater.finish_update(installed, gone_pid(), staged, open_app)
    assert opened == [("new", updater.AFTER_UPDATE)] and content(installed) == "new"
    assert [p.name for p in installed.parent.iterdir()] == [installed.name]
    assert not updater._swapping()


@pytest.mark.parametrize("how", ["silent", "crashes", "cannot open"])
def test_old_version_comes_back_if_the_new_one_does_not_start(apps, how):
    installed, staged = apps
    opened = []

    def open_app(app, args):
        opened.append((content(app), args[0]))
        if args[0] == updater.AFTER_UPDATE:
            if how == "cannot open":
                raise OSError("blocked")
            if how == "crashes":
                (updater.work_dir() / "started.txt").write_text(f"{gone_pid()} starting")

    assert not updater.finish_update(installed, gone_pid(), staged, open_app)
    assert opened == [("new", updater.AFTER_UPDATE), ("old", updater.UPDATE_FAILED)]
    assert content(installed) == "old"
    assert [p.name for p in installed.parent.iterdir()] == [installed.name]


def test_nothing_changes_if_the_copy_fails(apps, monkeypatch):
    installed, staged = apps
    opened = []

    def full_disk(_src, dst):
        dst.mkdir()
        raise OSError("disk full")

    monkeypatch.setattr(updater, "_copy", full_disk)
    assert not updater.finish_update(installed, gone_pid(), staged, lambda app, args: opened.append(args))
    assert opened == [[updater.UPDATE_FAILED]] and content(installed) == "old"
    assert [p.name for p in installed.parent.iterdir()] == [installed.name]


def test_waits_for_the_old_app_to_close(apps):
    installed, staged = apps
    assert updater._alive(os.getpid())
    assert not updater.finish_update(installed, os.getpid(), staged, lambda *_: pytest.fail("opened"))
    assert content(installed) == "old" and not updater._swapping()


def test_normal_start_cleans_up_but_not_during_a_swap(apps, monkeypatch):
    installed, _ = apps
    left = updater._beside(installed, "old")
    left.mkdir()
    monkeypatch.setattr(updater, "installed_app", lambda: installed)
    updater.started(["app"])
    assert left.exists() and updater.work_dir().exists()
    updater._lock().unlink()
    updater.started(["app"])
    assert not left.exists() and not updater.work_dir().exists() and content(installed) == "old"


def test_clean_up_works_without_is_mount(apps, monkeypatch):
    """Path.is_mount() raises on Windows before Python 3.12, which once stopped the app from opening."""

    def unsupported(_self):
        raise NotImplementedError

    monkeypatch.setattr(updater.Path, "is_mount", unsupported)
    monkeypatch.setattr(updater.sys, "platform", "win32")
    updater._lock().unlink()
    updater.clean_up()
    assert not updater.work_dir().exists()


def test_failed_clean_up_does_not_stop_the_app(monkeypatch, caplog):
    def broken():
        raise OSError("in use")

    monkeypatch.setattr(updater, "clean_up", broken)
    updater.started(["app"])()
    assert "Couldn't clean up" in caplog.text


def test_source_and_translocated_copies_cannot_update(tmp_path):
    assert updater.installed_app() is None
    assert updater.blocked_reason(None)
    app = tmp_path / "AppTranslocation" / "X" / "Trainer.app"
    app.mkdir(parents=True)
    assert "Applications" in updater.blocked_reason(app)
    assert updater.blocked_reason(tmp_path) is None


@pytest.mark.skipif(
    sys.platform == "win32" or not hasattr(os, "geteuid") or os.geteuid() == 0, reason="POSIX"
)
def test_read_only_folder_cannot_update(tmp_path):
    app = tmp_path / "ro" / "Trainer.app"
    app.mkdir(parents=True)
    app.parent.chmod(0o500)
    try:
        assert "can't change files" in updater.blocked_reason(app)
    finally:
        app.parent.chmod(0o700)


def test_prepare_refuses_bad_downloads(apps, tmp_path, monkeypatch):
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"not a zip")
    with pytest.raises(updater.UpdateError, match="unpacked"):
        updater.prepare(bad, "2027.1.1")
    empty = tmp_path / "empty.zip"
    with zipfile.ZipFile(empty, "w") as z:
        z.writestr(f"{updater.APP_NAME}/readme.txt", "no program in here")
    with pytest.raises(updater.UpdateError, match="doesn't start"):
        updater.prepare(empty, "2027.1.1")

    def says(version):
        def run(args, **_):
            (updater.work_dir() / "version.txt").write_text(version)

        monkeypatch.setattr(updater.subprocess, "run", run)

    says("2026.1.1")
    with pytest.raises(updater.UpdateError, match=r"2026\.1\.1"):
        updater.prepare(empty, "2027.1.1")
    says("2027.1.1")
    assert updater.prepare(empty, "2027.1.1") == updater.work_dir() / "app" / updater.APP_NAME


def test_version_check_loads_the_app(tmp_path):
    report = tmp_path / "v.txt"
    updater.report_version(report)
    assert report.read_text() == updater.__version__
