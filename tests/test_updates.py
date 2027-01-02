from __future__ import annotations

import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from trainer import settings, updater, updates


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize(
    "candidate, current, newer",
    [
        ("v2027.1.1", "0.1.0", True),
        ("2027.1.1.2", "2027.1.1", True),
        ("2027.1.10", "2027.1.9", True),
        ("2027.1.1", "2027.1.1", False),
        ("2026.12.31", "2027.1.1", False),
        ("2027.1.1", "0.0.0.dev0", False),  # running from source
        ("v0.1.0-beta.1", "0.0.1", False),
        ("", "0.1.0", False),
    ],
)
def test_is_newer(candidate, current, newer):
    assert updates.is_newer(candidate, current) is newer


def test_answer_is_remembered_until_dismissed_or_turned_off():
    assert updates.remember_answer(200, b'{"tag_name": "v2027.2.3"}')
    assert updates.available("2027.1.1") == "2027.2.3"
    assert updates.available("2027.2.3") is None
    settings.set_dismissed_version("2027.2.3")
    assert updates.available("2027.1.1") is None
    updates.remember_answer(200, b'{"tag_name": "v2027.3.1"}')
    assert updates.available("2027.1.1") == "2027.3.1"
    settings.set_check_updates(False)
    assert updates.available("2027.1.1") is None


def test_checks_once_a_day_and_only_in_releases():
    assert updates.check_due("2027.1.1") and not updates.check_due("0.0.0.dev0")
    assert updates.remember_answer(404, b"")  # only pre-releases so far
    assert not updates.check_due("2027.1.1")
    settings.set_latest_version("", time.time() - updates.CHECK_INTERVAL_S - 1)
    assert updates.check_due("2027.1.1")
    settings.set_check_updates(False)
    assert not updates.check_due("2027.1.1")


@pytest.mark.parametrize("status, body", [(None, b""), (403, b"{}"), (200, b"<html>"), (200, b"[]")])
def test_unusable_answers_are_retried(status, body):
    assert not updates.remember_answer(status, body)
    assert updates.check_due("2027.1.1")


def test_checker_asks_the_server(qapp):
    agents = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            agents.append(self.headers["User-Agent"])
            body = json.dumps({"tag_name": "v2027.2.3"}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args): ...

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    done = []
    url = f"http://127.0.0.1:{server.server_port}/"
    checker = updates.UpdateChecker(lambda: done.append(True), parent=qapp, url=url)
    try:
        for _ in range(2):  # the second start is within a day, so it doesn't ask again
            checker.start("2027.1.1")
            deadline = time.monotonic() + 5
            while not done and time.monotonic() < deadline:
                qapp.processEvents()
    finally:
        server.shutdown()
        server.server_close()
    assert done == [True] and agents == ["indoor-trainer/2027.1.1"]
    assert updates.available("2027.1.1") == "2027.2.3"


@pytest.fixture
def notice(qapp, monkeypatch):
    from trainer.ui.update_notice import UpdateNotice

    real = updates.available
    monkeypatch.setattr(updates, "available", lambda **kw: real("2027.1.1", **kw))
    monkeypatch.setattr(updater, "blocked_reason", lambda _app: None)
    n = UpdateNotice()
    yield n
    n.panel.hide()
    n.deleteLater()


def shown_buttons(notice) -> list[str]:
    buttons = (notice.update_btn, notice.cancel_btn, notice.page_btn, notice.skip_btn)
    return [b.text() for b in buttons if not b.isHidden()]


def test_notice_appears_and_can_be_skipped(notice):
    assert notice.isHidden()
    settings.set_latest_version("2027.2.3", time.time())
    notice.refresh()
    assert not notice.isHidden() and notice.text() == "Update available"
    notice.click()
    assert notice.panel.isVisible() and "2027.2.3" in notice.panel.title.text()
    assert shown_buttons(notice) == ["Update", "Skip"]
    notice.skip_btn.click()
    assert settings.get_dismissed_version() == "2027.2.3"
    assert notice.isHidden() and not notice.panel.isVisible()


def test_notice_follows_the_update(notice, monkeypatch):
    calls = []
    for name in ("begin", "cancel", "install"):
        monkeypatch.setattr(notice.updater, name, lambda name=name: calls.append(name))
    settings.set_latest_version("2027.2.3", time.time())
    notice.refresh()
    notice.click()
    notice.update_btn.click()
    assert calls == ["begin"] and not notice.panel.isVisible()
    notice.updater.percent = 43
    notice.updater._set("downloading")
    assert notice.text() == "Downloading 43%" and shown_buttons(notice) == ["Cancel download"]
    notice.updater._set("failed", "The download was damaged.")
    notice.click()
    assert notice.panel.text.text() == "The download was damaged."
    assert shown_buttons(notice) == ["Try again", "Download"]
    notice.updater._set("ready")
    assert not notice.panel.isVisible() and notice.text() == "Restart to update"
    notice.click()
    assert calls == ["begin", "install"] and not notice.panel.isVisible()


def test_notice_offers_the_download_page_if_the_app_cannot_update(notice, monkeypatch):
    monkeypatch.setattr(updater, "blocked_reason", lambda _app: "Move it first.")
    settings.set_latest_version("2027.2.3", time.time())
    notice.refresh()
    assert notice.panel.text.text() == "Move it first." and shown_buttons(notice) == ["Download", "Skip"]


def test_check_now(notice, tmp_path, monkeypatch):
    from trainer.ui.settings_view import SettingsView

    view = SettingsView(tmp_path, tmp_path, lambda _p: None, lambda _p: None, notice.show_found)
    asked = []
    monkeypatch.setattr(view._checker, "check_now", lambda: asked.append(True))
    assert not view.check_now_btn.isEnabled()  # the tests run from source
    view._check_now()
    assert asked and view.check_now_label.text() == "Checking…"
    view._check_failed()
    assert view.check_now_btn.isEnabled() and "Couldn't reach GitHub" in view.check_now_label.text()

    settings.set_latest_version("2027.1.1", time.time())
    view._checked()
    assert "is the latest version" in view.check_now_label.text() and notice.isHidden()

    # Shown even if it was skipped and automatic checks are off.
    settings.set_latest_version("2027.2.3", time.time())
    settings.set_dismissed_version("2027.2.3")
    settings.set_check_updates(False)
    view._checked()
    assert "2027.2.3 is available" in view.check_now_label.text() and not notice.isHidden()
    notice.skip_btn.click()
    assert notice.isHidden()


def test_check_now_ignores_the_daily_limit_and_reports_failure(qapp):
    settings.set_latest_version("", time.time())
    failed = []
    checker = updates.UpdateChecker(
        lambda: None, parent=qapp, url="http://127.0.0.1:1/", on_failed=lambda: failed.append(True)
    )
    checker.start("2027.1.1")
    checker.check_now("2027.1.1")
    deadline = time.monotonic() + 10
    while not failed and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)
    assert failed == [True]


# ---- downloading ------------------------------------------------------------


@pytest.fixture
def release(qapp, tmp_path, monkeypatch):
    """A local release server and an Updater for it; unpacking and trying out are faked."""
    monkeypatch.setattr(updater, "work_dir", lambda: tmp_path / "work")
    monkeypatch.setattr(updater, "prepare", lambda path, _version: tmp_path / path.read_text()[:3])
    payload = b"new" + b"x" * 500_000
    name = f"Indoor-Trainer-2027.2.3{'-windows.zip' if updates.sys.platform == 'win32' else '.dmg'}"
    asset = {"name": name, "size": len(payload), "digest": "sha256:" + hashlib.sha256(payload).hexdigest()}
    answer = {"tag_name": "v2027.2.3", "assets": [asset]}
    served = {"payload": payload}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps(answer).encode() if self.path == "/latest" else served["payload"]
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except ConnectionError:
                pass

        def log_message(self, *_args): ...

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    asset["browser_download_url"] = f"{base}/file"
    u = updates.Updater(parent=qapp, url=f"{base}/latest")

    def run() -> str:
        u.begin()
        deadline = time.monotonic() + 10
        while u.state in ("downloading", "preparing") and time.monotonic() < deadline:
            qapp.processEvents()
        return u.state

    yield u, run, asset, served
    server.shutdown()
    server.server_close()


def test_download_checks_and_installs(release, tmp_path, monkeypatch):
    u, run, _, _ = release
    assert run() == "ready", u.error
    assert u.version == "2027.2.3" and u.percent == 100
    done = []
    monkeypatch.setattr(updater, "installed_app", lambda: tmp_path / "installed")
    monkeypatch.setattr(updater, "start_swap", lambda staged, app: done.append((staged.name, app.name)))
    u.quit = lambda: done.append("quit")
    u.install()
    assert done == [("new", "installed"), "quit"]


def test_damaged_download_is_refused_and_can_be_retried(release):
    u, run, _, served = release
    good = served["payload"]
    served["payload"] = b"bad" + good[3:]
    assert run() == "failed" and "damaged" in u.error
    assert not list(updater.work_dir().iterdir())
    served["payload"] = good
    assert run() == "ready"


def test_release_without_checksum_or_file_is_refused(release):
    u, run, asset, _ = release
    asset["digest"] = None
    assert run() == "failed" and "checksum" in u.error
    asset["name"] = "something-else.txt"
    assert run() == "failed" and "no download" in u.error


def test_cancel(release, qapp):
    u, run, _, _ = release
    u.begin()
    u.cancel()
    for _ in range(50):
        qapp.processEvents()
    assert u.state == "idle"
    assert run() == "ready"


def test_each_system_gets_its_own_file():
    def asset(name):
        return {"name": name, "size": 1, "digest": "sha256:aa", "browser_download_url": "u"}

    release = {"tag_name": "v1", "assets": [asset("A-1-windows.zip"), asset("A-1.dmg")]}
    assert updates.find_asset(release, "win32").name == "A-1-windows.zip"
    assert updates.find_asset(release, "darwin").name == "A-1.dmg"
