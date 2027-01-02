"""Persistent user settings (QSettings) with per-user defaults."""

from __future__ import annotations

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QSettings

from . import APP_NAME, physics

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _data_dir(documents: Path) -> Path:
    """The app was called Indoor Trainer until January 2027. People who have that folder keep using it."""
    new, old = documents / APP_NAME, documents / "Indoor Trainer"
    return old if old.is_dir() and not new.exists() else new


# In ~/Documents so a packaged app (whose bundle is read-only and replaced on update)
# keeps rides and workouts somewhere users can find and back up.
DATA_DIR = _data_dir(Path.home() / "Documents")
DEFAULT_RIDES_DIR = DATA_DIR / "Rides"
DEFAULT_WORKOUTS_DIR = DATA_DIR / "Workouts"
# Where source checkouts kept data before the defaults moved to ~/Documents.
LEGACY_RIDES_DIR = PROJECT_ROOT / "rides"
LEGACY_WORKOUTS_DIR = PROJECT_ROOT / "workouts"


def log_dir() -> Path:
    """Per-user log folder, outside the app so it survives updates of a packaged build."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Logs" / APP_NAME
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA")
        return (Path(base) if base else Path.home() / "AppData" / "Local") / APP_NAME / "Logs"
    base = os.environ.get("XDG_STATE_HOME")
    return (Path(base) if base else Path.home() / ".local" / "state") / APP_NAME.lower()


LOG_FILE_NAME = "trainer.log"

DEFAULT_FTP_W = 200
DEFAULT_COUNTDOWN_S = 15
DEFAULT_CADENCE_RPM = 90

_RIDES_DIR_KEY = "rides_dir"
_WORKOUTS_DIR_KEY = "workouts_dir"
_FTP_KEY = "ftp_w"
_CADENCE_KEY = "preferred_cadence_rpm"
_SHOW_HR_KEY = "show_hr"
_TRAINER_ADDR_KEY = "trainer_address"
_TRAINER_NAME_KEY = "trainer_name"
_AUTO_CONNECT_KEY = "auto_connect"
_COUNTDOWN_KEY = "countdown_s"
_CHECK_UPDATES_KEY = "check_updates"
_LATEST_VERSION_KEY = "latest_version"
_UPDATES_CHECKED_KEY = "updates_checked_at"
_DISMISSED_VERSION_KEY = "dismissed_version"
_MASS_KEY = "physics_mass_kg"
_CDA_KEY = "physics_cda"
_CRR_KEY = "physics_crr"
_HR_ADDR_KEY = "hr_address"
_HR_NAME_KEY = "hr_name"
_LIBRARY_SORT_KEY = "library_sort"
_LIBRARY_SORT_REV_KEY = "library_sort_reversed"
_RIDES_SORT_KEY = "rides_sort"
_RIDES_SORT_REV_KEY = "rides_sort_reversed"
# Not cleared by reset_all, or resetting the folders would re-pin the legacy ones next launch.
_LEGACY_DIRS_CHECKED_KEY = "legacy_dirs_checked"


# Points settings at `<dir>/indoor-trainer.ini` instead of the user's real ones.
SETTINGS_DIR_ENV = "TRAINER_SETTINGS_DIR"
_headless_dir: str | None = None


def _store() -> QSettings:
    """The user's settings, except for tests and headless runs, which get a throwaway file.

    QSettings.setPath can't redirect the native store on macOS (a plist under
    ~/Library/Preferences), so a test run once wiped the real saved trainer, HR sensor,
    FTP and physics. Hence the explicit override, and offscreen runs never touch the real one.
    """
    global _headless_dir
    override = os.environ.get(SETTINGS_DIR_ENV)
    if not override and os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        if _headless_dir is None:
            _headless_dir = tempfile.mkdtemp(prefix="indoor-trainer-settings-")
            atexit.register(shutil.rmtree, _headless_dir, True)
        override = _headless_dir
    if override:
        return QSettings(str(Path(override) / "indoor-trainer.ini"), QSettings.IniFormat)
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


def get_workouts_dir() -> Path:
    value = _store().value(_WORKOUTS_DIR_KEY, "", type=str)
    return Path(value).expanduser() if value else DEFAULT_WORKOUTS_DIR


def set_workouts_dir(path: Path | None) -> None:
    """Save a custom workouts folder, or None to go back to the default."""
    s = _store()
    if path is None or path == DEFAULT_WORKOUTS_DIR:
        s.remove(_WORKOUTS_DIR_KEY)
    else:
        s.setValue(_WORKOUTS_DIR_KEY, str(path))
    s.sync()


def _has_files(folder: Path) -> bool:
    try:
        return any(not p.name.startswith(".") for p in folder.iterdir())
    except OSError:
        return False


def migrate_legacy_dirs(
    legacy_rides: Path = LEGACY_RIDES_DIR, legacy_workouts: Path = LEGACY_WORKOUTS_DIR
) -> None:
    """Keep a source checkout's existing data when the defaults moved to ~/Documents.

    If a folder was never chosen and the old project-relative folder has files, pin that
    folder as the user's choice instead of silently switching to an empty default. Nothing
    is moved. Runs once, so a later Reset in Settings sticks. Packaged builds have no
    project folder, so this never applies to them.
    """
    if getattr(sys, "frozen", False):
        return
    s = _store()
    if s.value(_LEGACY_DIRS_CHECKED_KEY, False, type=bool):
        return
    s.setValue(_LEGACY_DIRS_CHECKED_KEY, True)
    for key, legacy in ((_RIDES_DIR_KEY, legacy_rides), (_WORKOUTS_DIR_KEY, legacy_workouts)):
        if not s.value(key, "", type=str) and _has_files(legacy):
            s.setValue(key, str(legacy))
    s.sync()


def get_ftp() -> int:
    value = _store().value(_FTP_KEY, DEFAULT_FTP_W, type=int)
    return value if value > 0 else DEFAULT_FTP_W


def set_ftp(watts: int) -> None:
    s = _store()
    s.setValue(_FTP_KEY, int(watts))
    s.sync()


def get_preferred_cadence() -> int:
    value = _store().value(_CADENCE_KEY, DEFAULT_CADENCE_RPM, type=int)
    return value if value > 0 else DEFAULT_CADENCE_RPM


def set_preferred_cadence(rpm: int) -> None:
    s = _store()
    s.setValue(_CADENCE_KEY, int(rpm))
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
    for key in (
        _RIDES_DIR_KEY,
        _WORKOUTS_DIR_KEY,
        _FTP_KEY,
        _SHOW_HR_KEY,
        _TRAINER_ADDR_KEY,
        _TRAINER_NAME_KEY,
        _HR_ADDR_KEY,
        _HR_NAME_KEY,
        _MASS_KEY,
        _CDA_KEY,
        _CRR_KEY,
        _COUNTDOWN_KEY,
        _AUTO_CONNECT_KEY,
        _CHECK_UPDATES_KEY,
        _LATEST_VERSION_KEY,
        _UPDATES_CHECKED_KEY,
        _DISMISSED_VERSION_KEY,
        _LIBRARY_SORT_KEY,
        _LIBRARY_SORT_REV_KEY,
        _RIDES_SORT_KEY,
        _RIDES_SORT_REV_KEY,
        _CADENCE_KEY,
    ):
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


def _get_float(key: str, default: float) -> float:
    value = _store().value(key, default, type=float)
    return value if value > 0 else default


def _set_float(key: str, value: float) -> None:
    s = _store()
    s.setValue(key, float(value))
    s.sync()


def get_mass_kg() -> float:
    return _get_float(_MASS_KEY, physics.DEFAULT_MASS_KG)


def set_mass_kg(kg: float) -> None:
    _set_float(_MASS_KEY, kg)


def get_cda() -> float:
    return _get_float(_CDA_KEY, physics.DEFAULT_CDA)


def set_cda(cda: float) -> None:
    _set_float(_CDA_KEY, cda)


def get_crr() -> float:
    return _get_float(_CRR_KEY, physics.DEFAULT_CRR)


def set_crr(crr: float) -> None:
    _set_float(_CRR_KEY, crr)


def get_physics() -> dict[str, float]:
    """Keyword arguments for physics.virtual_speed_kph."""
    return {"mass_kg": get_mass_kg(), "cda": get_cda(), "crr": get_crr()}


def get_countdown_s() -> int:
    """Seconds of get-on-the-bike countdown before a workout starts (0 = none)."""
    value = _store().value(_COUNTDOWN_KEY, DEFAULT_COUNTDOWN_S, type=int)
    return value if value >= 0 else DEFAULT_COUNTDOWN_S


def set_countdown_s(seconds: int) -> None:
    s = _store()
    s.setValue(_COUNTDOWN_KEY, int(seconds))
    s.sync()


def get_auto_connect() -> bool:
    """Connect to remembered devices when a workout is opened. Off by default."""
    return _store().value(_AUTO_CONNECT_KEY, False, type=bool)


def set_auto_connect(enabled: bool) -> None:
    s = _store()
    s.setValue(_AUTO_CONNECT_KEY, bool(enabled))
    s.sync()


def get_check_updates() -> bool:
    """Ask GitHub once a day whether there's a newer version."""
    return _store().value(_CHECK_UPDATES_KEY, True, type=bool)


def set_check_updates(enabled: bool) -> None:
    s = _store()
    s.setValue(_CHECK_UPDATES_KEY, bool(enabled))
    s.sync()


def get_latest_version() -> str:
    """The newest published version as of the last check, or ""."""
    return _store().value(_LATEST_VERSION_KEY, "", type=str)


def get_updates_checked_at() -> float:
    return _store().value(_UPDATES_CHECKED_KEY, 0.0, type=float)


def set_latest_version(version: str, checked_at: float) -> None:
    s = _store()
    s.setValue(_LATEST_VERSION_KEY, version)
    s.setValue(_UPDATES_CHECKED_KEY, float(checked_at))
    s.sync()


def get_dismissed_version() -> str:
    """The version whose update notice was closed, or ""."""
    return _store().value(_DISMISSED_VERSION_KEY, "", type=str)


def set_dismissed_version(version: str) -> None:
    s = _store()
    s.setValue(_DISMISSED_VERSION_KEY, version)
    s.sync()


def get_library_sort() -> tuple[str, bool]:
    """Workout library sort as (key, reversed). Unknown keys fall back in the view."""
    s = _store()
    return s.value(_LIBRARY_SORT_KEY, "name", type=str), s.value(_LIBRARY_SORT_REV_KEY, False, type=bool)


def set_library_sort(key: str, reverse: bool) -> None:
    s = _store()
    s.setValue(_LIBRARY_SORT_KEY, key)
    s.setValue(_LIBRARY_SORT_REV_KEY, bool(reverse))
    s.sync()


def get_rides_sort() -> tuple[str, bool]:
    """Past rides sort as (key, reversed). Unknown keys fall back in the view."""
    s = _store()
    return s.value(_RIDES_SORT_KEY, "date", type=str), s.value(_RIDES_SORT_REV_KEY, False, type=bool)


def set_rides_sort(key: str, reverse: bool) -> None:
    s = _store()
    s.setValue(_RIDES_SORT_KEY, key)
    s.setValue(_RIDES_SORT_REV_KEY, bool(reverse))
    s.sync()
