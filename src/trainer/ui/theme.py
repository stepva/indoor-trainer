"""Visual theme: palette, training-zone colors, and the global Qt stylesheet."""

from __future__ import annotations

from PySide6.QtGui import QColor

# ---------- Palette ----------------------------------------------------------

BG = "#0e1014"  # window background
BG_ELEVATED = "#161922"  # slightly lighter band
BG_CARD = "#1c2030"  # card / tile
BORDER = "#272c3a"  # subtle separators
TEXT = "#e6e8ee"
TEXT_DIM = "#9aa1ad"
TEXT_MUTED = "#6a7180"

# Metric accents
ACCENT_POWER = "#4fc3f7"  # cyan/blue
ACCENT_TARGET = "#ffb74d"  # amber
ACCENT_HR = "#ff5e6c"  # red
ACCENT_CADENCE = "#67e8a3"  # green
ACCENT_SPEED = "#b794f4"  # purple
ACCENT_TIME = "#a3b1c6"  # slate
ACCENT_DIST = "#facc15"  # gold

PRIMARY = "#5b8def"
PRIMARY_HOVER = "#6e9cff"
DANGER = "#ef4444"
DANGER_MUTED = "#c27b7b"  # quiet warnings
STRAVA = "#fc4c02"  # Strava brand orange
STRAVA_HOVER = "#ff6a2b"


# ---------- Training-zone palette (Coggan 7-zone, thresholds in % of FTP) ----

ZONE_COLORS = [
    ("#5a6470", 55),  # Z1 Active recovery
    ("#3b82f6", 75),  # Z2 Endurance
    ("#10b981", 90),  # Z3 Tempo
    ("#f59e0b", 105),  # Z4 Threshold
    ("#f97316", 120),  # Z5 VO2 max
    ("#ef4444", 150),  # Z6 Anaerobic
    ("#a855f7", 9999),  # Z7 Neuromuscular
]


ZONE_NAMES = [
    "Active recovery",
    "Endurance",
    "Tempo",
    "Threshold",
    "VO2 max",
    "Anaerobic",
    "Neuromuscular",
]


def zone_index_for_watts(watts: int | None, ftp: int | None) -> int | None:
    """0-based Coggan zone for watts (None for no target). Falls back to absolute thresholds if no FTP."""
    if watts is None or watts <= 0:
        return None
    if ftp and ftp > 0:
        pct = (watts / ftp) * 100.0
    else:
        # Reasonable absolute fallback (assumes ~200 W FTP).
        pct = (watts / 200.0) * 100.0
    for i, (_, ceiling_pct) in enumerate(ZONE_COLORS):
        if pct < ceiling_pct:
            return i
    return len(ZONE_COLORS) - 1


def zone_color_for_watts(watts: int | None, ftp: int | None) -> QColor:
    """Pick a zone color from watts. Falls back to absolute thresholds if no FTP."""
    i = zone_index_for_watts(watts, ftp)
    return QColor(BORDER) if i is None else QColor(ZONE_COLORS[i][0])


# Drop-down menus. Also applied directly to each QMenu, because a parent row's
# `background: transparent` stylesheet would otherwise cascade into the popup.
MENU_QSS = f"""
QMenu {{
    background-color: {BG_ELEVATED};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 4px;
}}
QMenu::item {{
    color: {TEXT};
    background: transparent;
    padding: 6px 18px;
    border-radius: 5px;
    font-size: 13px;
}}
QMenu::item:selected {{
    background-color: {BG_CARD};
}}
QMenu::item:disabled {{
    color: {TEXT_MUTED};
}}
QMenu::separator {{
    height: 1px;
    background: {BORDER};
    margin: 4px 8px;
}}
"""

# ---------- Global stylesheet ------------------------------------------------

QSS = f"""
/* Default text color only — font size lives on each widget so the
   universal selector doesn't override per-tile metric sizes. */
QWidget {{
    color: {TEXT};
}}

QMainWindow, QWidget {{
    background-color: {BG};
}}

QStatusBar, QToolBar {{
    background: transparent;
    border: none;
}}

QLabel {{
    background: transparent;
}}

/* Cards (objectName="card") */
QFrame#card, QWidget#card {{
    background-color: {BG_CARD};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}

/* Buttons */
QPushButton {{
    background-color: {BG_CARD};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 8px 14px;
    color: {TEXT};
    font-weight: 500;
}}
QPushButton:hover {{
    border-color: {PRIMARY};
    color: {TEXT};
}}
QPushButton:pressed {{
    background-color: {BG_ELEVATED};
}}
QPushButton:disabled {{
    color: {TEXT_MUTED};
    border-color: {BORDER};
}}

/* Primary button */
QPushButton[primary="true"] {{
    background-color: {PRIMARY};
    border: 1px solid {PRIMARY};
    color: white;
    font-weight: 600;
}}
QPushButton[primary="true"]:hover {{
    background-color: {PRIMARY_HOVER};
    border-color: {PRIMARY_HOVER};
}}
QPushButton[primary="true"]:disabled {{
    background-color: #2c3346;
    border-color: #2c3346;
    color: {TEXT_MUTED};
}}

/* Strava button */
QPushButton[strava="true"] {{
    background-color: {STRAVA};
    border: 1px solid {STRAVA};
    color: white;
    font-weight: 600;
}}
QPushButton[strava="true"]:hover {{
    background-color: {STRAVA_HOVER};
    border-color: {STRAVA_HOVER};
}}

/* Danger button */
QPushButton[danger="true"] {{
    background-color: transparent;
    border: 1px solid {DANGER};
    color: #ff8b8b;
}}
QPushButton[danger="true"]:hover {{
    background-color: rgba(239, 68, 68, 0.12);
}}
QPushButton[danger="true"]:disabled {{
    border-color: {BORDER};
    color: {TEXT_MUTED};
}}

/* Inputs */
QLineEdit, QSpinBox, QComboBox, QAbstractSpinBox {{
    background-color: {BG_ELEVATED};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px 10px;
    selection-background-color: {PRIMARY};
}}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{
    border-color: {PRIMARY};
}}

/* Lists & tables */
QListWidget, QTableWidget {{
    background-color: {BG_CARD};
    border: 1px solid {BORDER};
    border-radius: 12px;
    padding: 4px;
    alternate-background-color: {BG_ELEVATED};
    gridline-color: {BORDER};
}}
QListWidget::item {{
    padding: 12px 14px;
    border-radius: 8px;
}}
QListWidget::item:selected, QListWidget::item:hover {{
    background-color: {BG_ELEVATED};
    color: {TEXT};
}}
QTableWidget {{
    gridline-color: {BORDER};
}}
QHeaderView::section {{
    background-color: {BG_ELEVATED};
    color: {TEXT_DIM};
    border: none;
    border-bottom: 1px solid {BORDER};
    padding: 8px 10px;
    font-weight: 500;
    font-size: 11px;
    letter-spacing: 1px;
    text-transform: uppercase;
}}
QTableWidget::item {{
    padding: 6px;
}}
QTableWidget::item:selected {{
    background-color: rgba(91, 141, 239, 0.18);
    color: {TEXT};
}}

/* Scrollbars */
QScrollBar:vertical, QScrollBar:horizontal {{
    background: transparent;
    border: none;
    width: 10px; height: 10px;
}}
QScrollBar::handle {{
    background: {BORDER};
    border-radius: 5px;
}}
QScrollBar::handle:hover {{
    background: #3a3f4d;
}}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    background: transparent; border: none; height: 0; width: 0;
}}

/* Progress bars (kept for any leftover use, our workout bar is custom) */
QProgressBar {{
    background-color: {BG_CARD};
    border: 1px solid {BORDER};
    border-radius: 6px;
    height: 8px;
    text-align: center;
}}
QProgressBar::chunk {{
    background-color: {PRIMARY};
    border-radius: 6px;
}}

/* Dialogs / message boxes */
QDialog, QMessageBox {{
    background-color: {BG};
}}

/* Tooltips */
QToolTip {{
    background-color: {BG_ELEVATED};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 4px 8px;
}}
"""

QSS += MENU_QSS
