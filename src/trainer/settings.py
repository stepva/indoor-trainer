"""Persistent user settings (QSettings) with project-relative defaults."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RIDES_DIR = PROJECT_ROOT / "rides"

_RIDES_DIR_KEY = "rides_dir"


def _store() -> QSettings:
    return QSettings("indoor-trainer", "indoor-trainer")


def get_rides_dir() -> Path:
    value = _store().value(_RIDES_DIR_KEY, "", type=str)
    return Path(value).expanduser() if value else DEFAULT_RIDES_DIR


def set_rides_dir(path: Path | None) -> None:
    """Save a custom rides folder, or None to go back to the default."""
    s = _store()
    if path is None or path == DEFAULT_RIDES_DIR:
        s.remove(_RIDES_DIR_KEY)
    else:
        s.setValue(_RIDES_DIR_KEY, str(path))
    s.sync()
