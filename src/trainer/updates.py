"""Is there a newer release on GitHub? Only tells the rider; installing stays manual.

The answer is remembered in settings, so the notice survives restarts while GitHub is
asked at most once a day.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable

from PySide6.QtCore import QObject, QUrl
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from . import __version__, settings

log = logging.getLogger(__name__)

# GitHub leaves drafts and pre-releases out of "latest".
LATEST_API_URL = "https://api.github.com/repos/stepva/indoor-trainer/releases/latest"
DOWNLOAD_PAGE_URL = "https://github.com/stepva/indoor-trainer/releases/latest"
CHECK_INTERVAL_S = 24 * 3600
TIMEOUT_MS = 10_000


def parse_version(text: str) -> tuple[int, ...] | None:
    """'v2027.1.1' -> (2027, 1, 1). None for anything else, such as a development version."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)", text.strip())
    return tuple(int(n) for n in m[1].split(".")) if m else None


def is_release(version: str = __version__) -> bool:
    return parse_version(version) is not None


def is_newer(candidate: str, current: str) -> bool:
    new, old = parse_version(candidate), parse_version(current)
    return new is not None and old is not None and new > old


def available(current: str = __version__) -> str | None:
    """The newer version to tell the rider about, if any."""
    latest = settings.get_latest_version()
    if not settings.get_check_updates() or latest == settings.get_dismissed_version():
        return None
    return latest if is_newer(latest, current) else None


def check_due(current: str = __version__) -> bool:
    if not is_release(current) or not settings.get_check_updates():
        return False
    return abs(time.time() - settings.get_updates_checked_at()) >= CHECK_INTERVAL_S


def remember_answer(status: int | None, body: bytes) -> bool:
    """Save GitHub's answer. False if it wasn't a usable one, so the next start asks again."""
    if status == 404:  # nothing but drafts and pre-releases so far
        latest = ""
    elif status == 200:
        try:
            latest = str(json.loads(body)["tag_name"]).removeprefix("v")
        except (ValueError, KeyError, TypeError):
            return False
    else:
        return False
    settings.set_latest_version(latest, time.time())
    return True


class UpdateChecker(QObject):
    """Asks GitHub in the background. Uses Qt because it trusts the system's certificates,
    which Python can't find in a packaged app.

    `parent` must outlive the check: dropping this right after an answer can crash Qt's network thread.
    """

    def __init__(self, on_checked: Callable[[], None], parent: QObject, url: str = LATEST_API_URL) -> None:
        super().__init__(parent)
        self._on_checked = on_checked
        self._url = url
        self._net = QNetworkAccessManager(self)

    def start(self, current: str = __version__) -> None:
        if not check_due(current):
            return
        request = QNetworkRequest(QUrl(self._url))
        request.setHeader(QNetworkRequest.UserAgentHeader, f"indoor-trainer/{current}")
        request.setRawHeader(b"Accept", b"application/vnd.github+json")
        request.setTransferTimeout(TIMEOUT_MS)
        reply = self._net.get(request)
        reply.finished.connect(lambda: self._finished(reply))

    def _finished(self, reply: QNetworkReply) -> None:
        status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
        if remember_answer(status, reply.readAll().data()):
            self._on_checked()
        else:
            log.info("Update check got no answer: %s", reply.errorString())  # usually just offline
        reply.deleteLater()
