"""The pill at the end of the tab bar that offers a newer version, and the panel it opens."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLayout, QPushButton, QVBoxLayout

from .. import settings, updater, updates
from . import theme

_PILL_QSS = f"""
QPushButton#updatePill {{
    background: rgba(91,141,239,0.12); border: 1px solid rgba(91,141,239,0.45); border-radius: 14px;
    padding: 0 12px; color: {theme.PRIMARY_HOVER}; font-size: 12px; font-weight: 600;
}}
QPushButton#updatePill:hover {{ background: rgba(91,141,239,0.24); }}
QPushButton#updatePill[look="busy"] {{
    background: transparent; border-color: {theme.BORDER}; color: {theme.TEXT_DIM};
}}
QPushButton#updatePill[look="ready"] {{
    background: {theme.PRIMARY}; border-color: {theme.PRIMARY}; color: white;
}}
QPushButton#updatePill[look="ready"]:hover {{ background: {theme.PRIMARY_HOVER}; }}
QPushButton#updatePill[look="failed"] {{
    background: transparent; border-color: {theme.DANGER_MUTED}; color: {theme.DANGER_MUTED};
}}
"""


class _Panel(QFrame):
    """Closes on Escape or a click elsewhere."""

    def __init__(self, parent: QPushButton) -> None:
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        # Otherwise clicking the pill to close this would open it again.
        self.setAttribute(Qt.WA_NoMouseReplay)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSizeConstraint(QLayout.SetFixedSize)  # shrinks again when the text gets shorter
        card = QFrame()
        card.setObjectName("updateCard")
        # Brighter edge than other cards, which it usually lies on top of.
        card.setStyleSheet(
            f"QFrame#updateCard {{ background: {theme.BG_CARD}; border-radius: 14px;"
            " border: 1px solid rgba(91,141,239,0.55); }"
        )
        card.setFixedWidth(340)
        outer.addWidget(card)
        body = QVBoxLayout(card)
        body.setContentsMargins(18, 16, 18, 16)
        body.setSpacing(6)
        self.title = QLabel()
        self.title.setStyleSheet(f"color: {theme.TEXT}; font-size: 15px; font-weight: 600;")
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 13px;")
        body.addWidget(self.title)
        body.addWidget(self.text)
        body.addSpacing(8)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(8)
        body.addLayout(self.buttons)


class UpdateNotice(QPushButton):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("updatePill")
        self.setStyleSheet(_PILL_QSS)
        self.setFixedSize(150, 28)  # fixed, so the percentage doesn't make it jitter
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(self._clicked)
        self.updater = updates.Updater(parent=self)
        self.updater.changed.connect(self.refresh)
        self._blocked: str | None = None
        self._blocked_known = False
        self._asked = False

        self.panel = _Panel(self)
        self.update_btn = QPushButton()
        self.update_btn.setProperty("primary", True)
        self.update_btn.clicked.connect(self._update)
        self.cancel_btn = QPushButton("Cancel download")
        self.cancel_btn.clicked.connect(self._cancel)
        self.page_btn = QPushButton("Download")
        self.page_btn.setToolTip("Opens the release page in your browser")
        self.page_btn.clicked.connect(self._open_page)
        self.skip_btn = QPushButton("Skip")
        self.skip_btn.setToolTip("Hide this until there's a newer version")
        self.skip_btn.clicked.connect(self._skip)
        for b in (self.update_btn, self.cancel_btn, self.page_btn, self.skip_btn):
            b.setFocusPolicy(Qt.NoFocus)
            self.panel.buttons.addWidget(b)
        self.panel.buttons.addStretch(1)
        self.refresh()

    def _blocked_reason(self) -> str | None:
        if not self._blocked_known:
            self._blocked = updater.blocked_reason(updater.installed_app())
            self._blocked_known = True
        return self._blocked

    def refresh(self) -> None:
        u, version = self.updater, updates.available(asked=self._asked)
        idle, failed = u.state == "idle", u.state == "failed"
        shown = not idle or version is not None
        self.setVisible(shown)
        if not shown or u.state == "ready":
            self.panel.hide()
        if not shown:
            return
        blocked = self._blocked_reason()
        pill, look, title, text = {
            "idle": (
                "Update available",
                "new",
                f"Version {version} is available",
                blocked or "It downloads while you carry on.",
            ),
            "downloading": (
                f"Downloading {u.percent}%",
                "busy",
                "Downloading the update",
                "You can keep using the app, or start a ride.",
            ),
            "preparing": ("Checking update…", "busy", "Checking the update", "This takes a few seconds."),
            "ready": ("Restart to update", "ready", "", ""),
            "failed": ("Update failed", "failed", "The update didn't work", u.error),
        }[u.state]
        self.setText(pill)
        self.setToolTip(f"Restart into version {u.version}" if u.state == "ready" else "")
        if self.property("look") != look:
            self.setProperty("look", look)
            self.style().unpolish(self)
            self.style().polish(self)
        self.panel.title.setText(title)
        self.panel.text.setText(text)
        self.update_btn.setVisible((idle or failed) and not blocked)
        self.update_btn.setText("Try again" if failed else "Update")
        self.cancel_btn.setVisible(u.state == "downloading")
        self.page_btn.setVisible(failed or (idle and blocked is not None))
        self.skip_btn.setVisible(idle)
        if self.panel.isVisible():
            self._place_panel()

    def show_found(self) -> None:
        """After a check by hand: show the result even if automatic checks are off."""
        self._asked = True
        self.refresh()

    def open_panel(self) -> None:
        self._place_panel()
        self.panel.show()

    def _place_panel(self) -> None:
        self.panel.layout().activate()
        self.panel.adjustSize()
        corner = self.mapToGlobal(QPoint(self.width(), self.height() + 8))
        self.panel.move(corner.x() - self.panel.width(), corner.y())

    def _clicked(self) -> None:
        if self.updater.state == "ready":
            self.updater.install()
        else:
            self.open_panel()

    def _update(self) -> None:
        self.panel.hide()
        self.updater.begin()

    def _cancel(self) -> None:
        self.panel.hide()
        self.updater.cancel()

    def _open_page(self) -> None:
        self.panel.hide()
        QDesktopServices.openUrl(QUrl(updates.DOWNLOAD_PAGE_URL))

    def _skip(self) -> None:
        settings.set_dismissed_version(settings.get_latest_version())
        self.refresh()
