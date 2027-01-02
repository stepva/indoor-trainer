"""Is there a newer release on GitHub, and downloading it. updater.py does the installing.

The answer is remembered in settings, so the notice survives restarts while GitHub is
asked at most once a day.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QObject, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from . import __version__, settings, updater
from .updater import UpdateError

log = logging.getLogger(__name__)

# GitHub leaves drafts and pre-releases out of "latest".
LATEST_API_URL = "https://api.github.com/repos/stepva/indoor-trainer/releases/latest"
DOWNLOAD_PAGE_URL = "https://github.com/stepva/indoor-trainer/releases/latest"
CHECK_INTERVAL_S = 24 * 3600
TIMEOUT_MS = 10_000
DOWNLOAD_STALL_MS = 30_000


def parse_version(text: str) -> tuple[int, ...] | None:
    """'v2027.1.1' -> (2027, 1, 1). None for anything else, such as a development version."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)", text.strip())
    return tuple(int(n) for n in m[1].split(".")) if m else None


def is_release(version: str = __version__) -> bool:
    return parse_version(version) is not None


def is_newer(candidate: str, current: str) -> bool:
    new, old = parse_version(candidate), parse_version(current)
    return new is not None and old is not None and new > old


def available(current: str = __version__, *, asked: bool = False) -> str | None:
    """The newer version to tell the rider about, if any. `asked`: they checked by hand, so the setting doesn't count."""
    latest = settings.get_latest_version()
    if not (asked or settings.get_check_updates()) or latest == settings.get_dismissed_version():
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


def _api_request(url: str, current: str = __version__) -> QNetworkRequest:
    request = QNetworkRequest(QUrl(url))
    request.setHeader(QNetworkRequest.UserAgentHeader, f"indoor-trainer/{current}")
    request.setRawHeader(b"Accept", b"application/vnd.github+json")
    request.setTransferTimeout(TIMEOUT_MS)
    return request


class UpdateChecker(QObject):
    """Asks GitHub in the background. Uses Qt because it trusts the system's certificates,
    which Python can't find in a packaged app.

    `parent` must outlive the check: dropping this right after an answer can crash Qt's network thread.
    """

    def __init__(
        self,
        on_checked: Callable[[], None],
        parent: QObject,
        url: str = LATEST_API_URL,
        on_failed: Callable[[], None] = lambda: None,
    ) -> None:
        super().__init__(parent)
        self._on_checked = on_checked
        self._on_failed = on_failed
        self._url = url
        self._net = QNetworkAccessManager(self)

    def start(self, current: str = __version__) -> None:
        if check_due(current):
            self.check_now(current)

    def check_now(self, current: str = __version__) -> None:
        reply = self._net.get(_api_request(self._url, current))
        reply.finished.connect(lambda: self._finished(reply))

    def _finished(self, reply: QNetworkReply) -> None:
        status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
        if remember_answer(status, reply.readAll().data()):
            self._on_checked()
        else:
            log.info("Update check got no answer: %s", reply.errorString())  # usually just offline
            self._on_failed()
        reply.deleteLater()


@dataclass
class Asset:
    version: str
    name: str
    url: str
    size: int
    sha256: str


def find_asset(release: dict, platform: str = sys.platform) -> Asset:
    """This system's file in GitHub's answer about a release."""
    ending = "-windows.zip" if platform == "win32" else ".dmg"
    for a in release.get("assets", []):
        if a["name"].endswith(ending):
            kind, _, sha256 = (a.get("digest") or "").partition(":")
            if kind != "sha256" or not sha256:
                raise UpdateError("The update has no checksum, so it can't be checked.")
            version = str(release["tag_name"]).removeprefix("v")
            return Asset(version, Path(a["name"]).name, a["browser_download_url"], a["size"], sha256)
    raise UpdateError("The new version has no download for this computer yet.")


class Updater(QObject):
    """Downloads and checks the latest release, then swaps it in when asked to.

    `state` is idle, downloading, preparing, ready or failed. Like UpdateChecker, its parent
    must live as long as the app.
    """

    changed = Signal()
    _prepared = Signal(object)  # from the worker thread: the new app's Path, or an exception

    def __init__(self, parent: QObject, url: str = LATEST_API_URL) -> None:
        super().__init__(parent)
        self.url = url
        self.state, self.percent, self.error, self.version = "idle", 0, "", ""
        self._net = QNetworkAccessManager(self)
        self._reply: QNetworkReply | None = None
        self._file = None
        self._staged: Path | None = None
        self._prepared.connect(self._on_prepared)
        self.quit: Callable[[], None] = QCoreApplication.quit

    def _set(self, state: str, error: str = "") -> None:
        self.state, self.error = state, error
        if error:
            log.warning("Update: %s", error)
        self.changed.emit()

    def fail(self, error: str) -> None:
        self._set("failed", error)

    def begin(self) -> None:
        if self.state in ("downloading", "preparing", "ready"):
            return
        self.percent = 0
        self._set("downloading")
        reply = self._reply = self._net.get(_api_request(self.url))
        reply.finished.connect(lambda: self._guard(reply, self._got_release))

    def cancel(self) -> None:
        if self.state == "downloading" and self._reply is not None:
            reply, self._reply = self._reply, None
            self._set("idle")
            reply.abort()

    def _guard(self, reply: QNetworkReply, then: Callable[[QNetworkReply], None]) -> None:
        """Run a step for a finished reply, turning problems into the failed state."""
        cancelled = reply is not self._reply
        try:
            if not cancelled:
                self._reply = None
                if reply.error() != QNetworkReply.NoError:
                    raise UpdateError(f"The update couldn't be downloaded: {reply.errorString()}")
                then(reply)
        except UpdateError as exc:
            self.fail(str(exc))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            log.exception("Update failed")
            self.fail(f"The update couldn't be downloaded: {exc}")
        finally:
            if self._reply is None and self._file is not None:
                self._file.close()
                self._file = None
            reply.deleteLater()

    def _got_release(self, reply: QNetworkReply) -> None:
        asset = find_asset(json.loads(reply.readAll().data()))
        if is_release() and not is_newer(asset.version, __version__):
            raise UpdateError("You already have the newest version.")
        updater.clean_up()
        updater.work_dir().mkdir(parents=True, exist_ok=True)
        path = updater.work_dir() / asset.name
        self._file = path.open("wb")
        digest = hashlib.sha256()
        request = QNetworkRequest(QUrl(asset.url))  # GitHub redirects; Qt follows, but never to plain http
        request.setTransferTimeout(DOWNLOAD_STALL_MS)
        download = self._reply = self._net.get(request)

        def received() -> None:
            if download is not self._reply:
                return
            data = download.readAll().data()
            try:
                self._file.write(data)
            except OSError as exc:
                self._reply = None
                self.fail(f"The update couldn't be saved: {exc}")
                download.abort()
                return
            digest.update(data)
            percent = min(100, self._file.tell() * 100 // max(1, asset.size))
            if percent != self.percent:
                self.percent = percent
                self.changed.emit()

        def complete(reply: QNetworkReply) -> None:
            rest = reply.readAll().data()
            self._file.write(rest)
            digest.update(rest)
            self._file.close()
            if digest.hexdigest() != asset.sha256:
                path.unlink(missing_ok=True)
                raise UpdateError("The download was damaged. Please try again.")
            self.version = asset.version
            self._set("preparing")
            threading.Thread(target=self._prepare, args=(path, asset.version), daemon=True).start()

        download.readyRead.connect(received)
        download.finished.connect(lambda: self._guard(download, complete))

    def _prepare(self, path: Path, version: str) -> None:
        try:
            result = updater.prepare(path, version)
            path.unlink(missing_ok=True)
        except Exception as exc:
            result = exc
        self._prepared.emit(result)

    def _on_prepared(self, result: Path | Exception) -> None:
        if isinstance(result, Exception):
            self.fail(str(result))
        else:
            self._staged = result
            self._set("ready")

    def install(self) -> None:
        """Hand over to the new version and quit."""
        app = updater.installed_app()
        if self.state != "ready" or app is None:
            return
        try:
            updater.start_swap(self._staged, app)
        except (UpdateError, OSError) as exc:
            self.fail(str(exc))
            return
        self.quit()
