"""Tabs along the top of the window for moving between the main screens."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QPushButton, QWidget

from . import theme

# Flat with an underline, so they don't look like the buttons that do something.
_QSS = f"""
QFrame#nav {{ background: {theme.BG_ELEVATED}; border: none; border-bottom: 1px solid {theme.BORDER}; }}
QPushButton#tab {{
    background: transparent; border: none; border-radius: 0; border-bottom: 2px solid transparent;
    padding: 14px 4px 12px 4px; margin: 0 12px; color: {theme.TEXT_DIM}; font-size: 14px; font-weight: 600;
}}
QPushButton#tab:hover {{ color: {theme.TEXT}; }}
QPushButton#tab:checked {{ color: {theme.TEXT}; border-bottom-color: {theme.PRIMARY}; }}
"""


class NavBar(QFrame):
    def __init__(self, tabs: list[tuple[str, Callable[[], None]]], right: QWidget) -> None:
        super().__init__()
        self.setObjectName("nav")
        self.setStyleSheet(_QSS)
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 0, 20, 0)
        row.setSpacing(0)
        group = QButtonGroup(self)
        self.buttons: list[QPushButton] = []
        for name, on_open in tabs:
            b = QPushButton(name)
            b.setObjectName("tab")
            b.setCheckable(True)
            b.setFocusPolicy(Qt.NoFocus)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda *_, go=on_open: go())
            group.addButton(b)
            row.addWidget(b)
            self.buttons.append(b)
        row.addStretch(1)
        row.addWidget(right)

    def set_current(self, index: int) -> None:
        self.buttons[index].setChecked(True)
