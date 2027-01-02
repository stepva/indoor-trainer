"""The bar above the workouts that offers a newer version and installs it."""

from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton

from .. import settings, updater, updates
from . import theme


class UpdateNotice(QFrame):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("card")
        self.updater = updates.Updater(parent=self)
        self.updater.changed.connect(self.refresh)
        self._blocked: str | None = None
        self._blocked_known = False

        row = QHBoxLayout(self)
        row.setContentsMargins(16, 8, 8, 8)
        self.label = QLabel()
        self.label.setStyleSheet(f"color: {theme.TEXT}; font-size: 13px; background: transparent;")
        self.label.setWordWrap(True)
        row.addWidget(self.label, 1)
        self.update_btn = QPushButton("Update")
        self.update_btn.setProperty("primary", True)
        self.update_btn.clicked.connect(lambda *_: self.updater.begin())
        self.restart_btn = QPushButton("Restart to update")
        self.restart_btn.setProperty("primary", True)
        self.restart_btn.clicked.connect(lambda *_: self.updater.install())
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(lambda *_: self.updater.cancel())
        self.page_btn = QPushButton()
        self.page_btn.setToolTip("Opens the release page in your browser")
        self.page_btn.clicked.connect(lambda *_: QDesktopServices.openUrl(QUrl(updates.DOWNLOAD_PAGE_URL)))
        self.skip_btn = QPushButton("Skip this version")
        self.skip_btn.clicked.connect(self._skip)
        for b in (self.update_btn, self.restart_btn, self.cancel_btn, self.page_btn, self.skip_btn):
            row.addWidget(b)
        self.refresh()

    def _blocked_reason(self) -> str | None:
        if not self._blocked_known:
            self._blocked = updater.blocked_reason(updater.installed_app())
            self._blocked_known = True
        return self._blocked

    def refresh(self) -> None:
        u, version = self.updater, updates.available()
        idle, failed = u.state == "idle", u.state == "failed"
        self.setVisible(not idle or version is not None)
        if not idle or version is not None:
            blocked = self._blocked_reason()
            self.label.setText(
                {
                    "idle": f"Version {version} is available" + (f". {blocked}" if blocked else ""),
                    "downloading": f"Downloading the update… {u.percent}%",
                    "preparing": "Checking the update…",
                    "ready": f"Version {u.version} is ready",
                    "failed": u.error,
                }[u.state]
            )
            self.update_btn.setVisible((idle or failed) and not blocked)
            self.update_btn.setText("Try again" if failed else "Update")
            self.page_btn.setText("Download" if failed or blocked else "What's new")
        self.restart_btn.setVisible(u.state == "ready")
        self.cancel_btn.setVisible(u.state == "downloading")
        self.page_btn.setVisible(idle or failed)
        self.skip_btn.setVisible(idle)

    def _skip(self) -> None:
        settings.set_dismissed_version(settings.get_latest_version())
        self.refresh()
