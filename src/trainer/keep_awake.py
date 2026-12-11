"""Keep the computer awake and responsive during a ride.

macOS: `caffeinate -w <our pid>` keeps the display and system awake (and dies
with the app even if it crashes), plus an NSProcessInfo activity opts out of
App Nap, which otherwise throttles our 1 Hz timer when the window is hidden or
the display is off. Windows uses SetThreadExecutionState, released at process
exit. Other platforms are a no-op. Failures are logged, never raised: a
sleeping screen is annoying, a crashed ride is worse.
"""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys

log = logging.getLogger(__name__)

_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001
_ES_DISPLAY_REQUIRED = 0x00000002

# NSActivityOptions
_NS_ACTIVITY_USER_INITIATED = 0x00FFFFFF
_NS_ACTIVITY_LATENCY_CRITICAL = 0xFF00000000

_proc: subprocess.Popen | None = None
_activity: int | None = None
_held = False


def caffeinate_cmd(pid: int) -> list[str]:
    return ["caffeinate", "-d", "-i", "-w", str(pid)]


def _set_windows_state(flags: int) -> None:
    ctypes.windll.kernel32.SetThreadExecutionState(flags)


def _objc():
    ctypes.cdll.LoadLibrary("/System/Library/Frameworks/Foundation.framework/Foundation")
    objc = ctypes.cdll.LoadLibrary("/usr/lib/libobjc.dylib")
    objc.objc_getClass.restype = ctypes.c_void_p
    objc.objc_getClass.argtypes = [ctypes.c_char_p]
    objc.sel_registerName.restype = ctypes.c_void_p
    objc.sel_registerName.argtypes = [ctypes.c_char_p]
    return objc


def _send(objc, receiver, selector: bytes, *args: tuple[type, object]):
    """objc_msgSend with explicit argument types (required on arm64)."""
    fn = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, *(t for t, _ in args))(
        ("objc_msgSend", objc)
    )
    return fn(receiver, objc.sel_registerName(selector), *(v for _, v in args))


def _begin_activity() -> int | None:
    objc = _objc()
    info = _send(objc, objc.objc_getClass(b"NSProcessInfo"), b"processInfo")
    reason = _send(
        objc,
        objc.objc_getClass(b"NSString"),
        b"stringWithUTF8String:",
        (ctypes.c_char_p, b"Indoor trainer ride in progress"),
    )
    token = _send(
        objc,
        info,
        b"beginActivityWithOptions:reason:",
        (ctypes.c_uint64, _NS_ACTIVITY_USER_INITIATED | _NS_ACTIVITY_LATENCY_CRITICAL),
        (ctypes.c_void_p, reason),
    )
    return _send(objc, token, b"retain") if token else None


def _end_activity(token: int) -> None:
    objc = _objc()
    info = _send(objc, objc.objc_getClass(b"NSProcessInfo"), b"processInfo")
    _send(objc, info, b"endActivity:", (ctypes.c_void_p, token))
    _send(objc, token, b"release")


def acquire() -> None:
    global _proc, _activity, _held
    if _held:
        return
    try:
        if sys.platform == "darwin":
            _proc = subprocess.Popen(
                caffeinate_cmd(os.getpid()),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                _activity = _begin_activity()
            except Exception:
                log.warning("Could not opt out of App Nap", exc_info=True)
        elif sys.platform == "win32":
            _set_windows_state(_ES_CONTINUOUS | _ES_SYSTEM_REQUIRED | _ES_DISPLAY_REQUIRED)
        else:
            return
        _held = True
        log.info("Keeping the computer awake for the ride")
    except Exception:
        log.warning("Could not prevent sleep", exc_info=True)


def release() -> None:
    global _proc, _activity, _held
    if not _held:
        return
    _held = False
    try:
        if _activity is not None:
            _end_activity(_activity)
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
        _activity = None


def is_held() -> bool:
    return _held
