"""Keep the computer (and display) awake during a ride.

macOS uses `caffeinate -w <our pid>` so the assertion dies with the app even
if it crashes; Windows uses SetThreadExecutionState, which is also released at
process exit. Other platforms are a no-op. Failures are logged, never raised:
a sleeping screen is annoying, a crashed ride is worse.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys

log = logging.getLogger(__name__)

_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001
_ES_DISPLAY_REQUIRED = 0x00000002

_proc: subprocess.Popen | None = None
_held = False


def caffeinate_cmd(pid: int) -> list[str]:
    return ["caffeinate", "-d", "-i", "-w", str(pid)]


def _set_windows_state(flags: int) -> None:
    import ctypes

    ctypes.windll.kernel32.SetThreadExecutionState(flags)


def acquire() -> None:
    global _proc, _held
    if _held:
        return
    try:
        if sys.platform == "darwin":
            _proc = subprocess.Popen(
                caffeinate_cmd(os.getpid()),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        elif sys.platform == "win32":
            _set_windows_state(_ES_CONTINUOUS | _ES_SYSTEM_REQUIRED | _ES_DISPLAY_REQUIRED)
        else:
            return
        _held = True
        log.info("Keeping the computer awake for the ride")
    except Exception:
        log.warning("Could not prevent sleep", exc_info=True)


def release() -> None:
    global _proc, _held
    if not _held:
        return
    _held = False
    try:
        if _proc is not None:
            _proc.terminate()
            _proc.wait(timeout=2)
        elif sys.platform == "win32":
            _set_windows_state(_ES_CONTINUOUS)
        log.info("Allowing sleep again")
    except Exception:
        log.warning("Could not release sleep prevention", exc_info=True)
    finally:
        _proc = None


def is_held() -> bool:
    return _held
