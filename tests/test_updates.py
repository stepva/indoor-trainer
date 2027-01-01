from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from trainer import settings, updates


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


def test_library_shows_and_hides_the_notice(qapp, tmp_path, monkeypatch):
    from trainer.ui import library_view
    from trainer.workout.library import WorkoutLibrary

    real = updates.available
    monkeypatch.setattr(updates, "available", lambda: real("2027.1.1"))
    view = library_view.LibraryView(WorkoutLibrary(tmp_path), lambda _w: None, lambda _w: None)
    assert view.update_notice.isHidden()
    settings.set_latest_version("2027.2.3", time.time())
    view.refresh_update_notice()
    assert not view.update_notice.isHidden() and "2027.2.3" in view.update_label.text()
    view.update_dismiss_btn.click()
    assert settings.get_dismissed_version() == "2027.2.3"
    assert view.update_notice.isHidden()
