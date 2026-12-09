"""Persistent user settings (QSettings) with project-relative defaults."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RIDES_DIR = PROJECT_ROOT / "rides"

DEFAULT_FTP_W = 200

_RIDES_DIR_KEY = "rides_dir"
_FTP_KEY = "ftp_w"
_SHOW_HR_KEY = "show_hr"
_TRAINER_ADDR_KEY = "trainer_address"
_TRAINER_NAME_KEY = "trainer_name"
_HR_ADDR_KEY = "hr_address"
_HR_NAME_KEY = "hr_name"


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


def get_ftp() -> int:
    value = _store().value(_FTP_KEY, DEFAULT_FTP_W, type=int)
    return value if value > 0 else DEFAULT_FTP_W


def set_ftp(watts: int) -> None:
    s = _store()
    s.setValue(_FTP_KEY, int(watts))
    s.sync()


def get_trainer() -> tuple[str, str] | None:
    """The remembered trainer as (address, name), or None."""
    s = _store()
    address = s.value(_TRAINER_ADDR_KEY, "", type=str)
    if not address:
        return None
    return address, s.value(_TRAINER_NAME_KEY, "", type=str)


def set_trainer(address: str, name: str) -> None:
    s = _store()
    s.setValue(_TRAINER_ADDR_KEY, address)
    s.setValue(_TRAINER_NAME_KEY, name or "")
    s.sync()


def clear_trainer() -> None:
    s = _store()
    s.remove(_TRAINER_ADDR_KEY)
    s.remove(_TRAINER_NAME_KEY)
    s.sync()


def get_show_hr() -> bool:
    return _store().value(_SHOW_HR_KEY, True, type=bool)


def set_show_hr(show: bool) -> None:
    s = _store()
    s.setValue(_SHOW_HR_KEY, bool(show))
    s.sync()


def reset_all() -> None:
    """Remove every saved setting so all getters return their defaults."""
    s = _store()
    for key in (_RIDES_DIR_KEY, _FTP_KEY, _SHOW_HR_KEY, _TRAINER_ADDR_KEY, _TRAINER_NAME_KEY,
                _HR_ADDR_KEY, _HR_NAME_KEY):
        s.remove(key)
    s.sync()


def get_hr_device() -> tuple[str, str] | None:
    """The remembered heart rate sensor as (address, name), or None."""
    s = _store()
    address = s.value(_HR_ADDR_KEY, "", type=str)
    if not address:
        return None
    return address, s.value(_HR_NAME_KEY, "", type=str)


def set_hr_device(address: str, name: str) -> None:
    s = _store()
    s.setValue(_HR_ADDR_KEY, address)
    s.setValue(_HR_NAME_KEY, name or "")
    s.sync()


def clear_hr_device() -> None:
    s = _store()
    s.remove(_HR_ADDR_KEY)
    s.remove(_HR_NAME_KEY)
    s.sync()
