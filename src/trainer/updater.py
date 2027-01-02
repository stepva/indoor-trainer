"""Replaces the installed app with a newer one. No Qt, so the swap can run without a window.

1. `prepare` unpacks the download into the work folder and checks that the new app starts.
2. `start_swap` launches that new copy with --finish-update, and the running app quits.
3. `finish_update`, in the new copy, waits for the old app to close, swaps itself into its
   place, opens it, and puts the old one back if the new one doesn't come up.

Files the app downloads itself don't get the "from the internet" mark that browsers add, which
is what triggers the untrusted-app warnings.
"""

from __future__ import annotations

import logging
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import zipfile
from collections.abc import Callable
from pathlib import Path

from . import APP_NAME, __version__, settings

log = logging.getLogger(__name__)

LOG_NAME = "update.log"
QUIT_LIMIT_S = 60
RENAME_LIMIT_S = 30  # Windows virus scanners hold on to files for a moment
START_LIMIT_S = 120  # the first start can be slow while a virus scanner reads everything
LOCK_MAX_AGE_S = 900

AFTER_UPDATE = "--after-update"
UPDATE_FAILED = "--update-failed"


class UpdateError(Exception):
    """Shown to the rider as is."""


# ---- where things are ---------------------------------------------------------


def work_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return base / APP_NAME / "Update"
    return Path.home() / "Library" / "Caches" / APP_NAME / "Update"


def installed_app() -> Path | None:
    """The .app bundle (macOS) or app folder (Windows) this is running from; None from source."""
    if not getattr(sys, "frozen", False):
        return None
    exe = Path(sys.executable).resolve()
    if sys.platform == "darwin":
        return exe.parents[2] if exe.parents[2].suffix == ".app" else None
    return exe.parent if sys.platform == "win32" else None


def exe_in(app: Path) -> Path:
    return app / "Contents" / "MacOS" / APP_NAME if sys.platform == "darwin" else app / f"{APP_NAME}.exe"


def blocked_reason(app: Path | None) -> str | None:
    """Why this copy can't update itself, or None if it can."""
    if app is None:
        return "This copy can't update itself."
    if "AppTranslocation" in app.parts:  # macOS runs it from a read-only copy until it's moved
        return f"Move {APP_NAME} to your Applications folder so it can update itself."
    try:
        with tempfile.TemporaryDirectory(dir=app.parent, prefix=".cranker-"):
            pass
        if not os.access(app, os.W_OK):
            raise PermissionError
    except OSError:
        return f"{APP_NAME} can't change files in {app.parent}, so it can't update itself."
    return None


def _lock() -> Path:
    return work_dir() / "swapping"


def _swapping() -> bool:
    try:
        return time.time() - _lock().stat().st_mtime < LOCK_MAX_AGE_S
    except OSError:
        return False


def _beside(app: Path, kind: str) -> Path:
    return app.with_name(f".{app.name}.{kind}")


def _remove(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


def _unmount(mount: Path) -> None:
    # Only Macs have disk images, and is_mount() raises on Windows before Python 3.12.
    if sys.platform == "darwin" and mount.is_mount():
        subprocess.run(["hdiutil", "detach", str(mount), "-force"], capture_output=True)


def clean_up() -> None:
    """Remove what an earlier update left behind. Does nothing while a swap is under way."""
    if _swapping():
        return
    _unmount(work_dir() / "mount")
    _remove(work_dir())
    app = installed_app()
    if app is not None:
        _remove(_beside(app, "old"))
        _remove(_beside(app, "new"))


# ---- in the running app -----------------------------------------------------


def _run(args: list[str], timeout: float) -> None:
    done = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout)
    if done.returncode:
        raise UpdateError(f"{Path(args[0]).name} failed: {done.stderr.strip() or done.returncode}")


def _unpack(archive: Path, into: Path) -> Path:
    if archive.suffix == ".dmg":
        mount = work_dir() / "mount"
        mount.mkdir(exist_ok=True)
        attach = ["hdiutil", "attach", str(archive), "-nobrowse", "-readonly", "-noautoopen"]
        _run([*attach, "-mountpoint", str(mount)], 120)
        try:
            # ditto keeps the bundle's symlinks, permissions and code signature intact.
            _run(["ditto", str(mount / f"{APP_NAME}.app"), str(into / f"{APP_NAME}.app")], 300)
        finally:
            _unmount(mount)
        return into / f"{APP_NAME}.app"
    with zipfile.ZipFile(archive) as z:
        z.extractall(into)
    return into / APP_NAME


def _clean_env() -> dict[str, str]:
    """Without what PyInstaller and its Qt hook set for this copy, which would mislead the other one."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_PYI", "_MEI", "QT_", "QML"))}
    return {**env, "PYINSTALLER_RESET_ENVIRONMENT": "1"}


def _check_starts(app: Path, version: str) -> None:
    report = work_dir() / "version.txt"
    try:
        subprocess.run(
            [str(exe_in(app)), "--version-check", str(report)],
            env=_clean_env(), cwd=work_dir(), timeout=START_LIMIT_S, check=True, capture_output=True,
        )  # fmt: skip
        found = report.read_text(encoding="utf-8")
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("The new version didn't start: %s", exc)
        raise UpdateError("The new version doesn't start on this computer.") from exc
    if found != version:
        raise UpdateError(f"The download is version {found}, not {version}.")


def prepare(archive: Path, version: str) -> Path:
    """Unpack and try out a downloaded release. Slow; returns the new app."""
    into = work_dir() / "app"
    _remove(into)
    into.mkdir(parents=True)
    try:
        app = _unpack(archive, into)
    except (OSError, zipfile.BadZipFile, subprocess.SubprocessError) as exc:
        raise UpdateError(f"The update couldn't be unpacked: {exc}") from exc
    _check_starts(app, version)
    return app


def _spawn(args: list[str]) -> subprocess.Popen:
    """Start a process that outlives this one and holds on to none of its files."""
    flags = 0
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.kernel32.SetDllDirectoryW(None)  # PyInstaller's setting is inherited
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    return subprocess.Popen(
        args, env=_clean_env(),
        cwd=Path.home(),  # Windows can't rename a folder that is some process's current one
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=flags, start_new_session=sys.platform != "win32",
    )  # fmt: skip


def start_swap(staged: Path, app: Path) -> None:
    """Hand over to the new copy. The caller must quit right after."""
    _lock().touch()
    try:
        _spawn([str(exe_in(staged)), "--finish-update", str(app), str(os.getpid())])
    except OSError as exc:
        _lock().unlink(missing_ok=True)
        raise UpdateError(f"The update couldn't be started: {exc}") from exc


# ---- in the new copy, without a window ------------------------------------------


def report_version(path: Path) -> None:
    """--version-check: load what the real app loads, then say which version this is."""
    import bleak  # noqa: F401

    from .ui import main_window  # noqa: F401

    path.write_text(__version__, encoding="utf-8")


def _alive(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes

        # os.kill(pid, 0) would end the process on Windows.
        k32 = ctypes.WinDLL("kernel32")
        k32.OpenProcess.restype = ctypes.c_void_p
        handle = k32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return False
        try:
            return k32.WaitForSingleObject(ctypes.c_void_p(handle), 0) == 0x102  # WAIT_TIMEOUT
        finally:
            k32.CloseHandle(ctypes.c_void_p(handle))
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def _wait(condition: Callable[[], bool], limit_s: float) -> bool:
    deadline = time.monotonic() + limit_s
    while not condition():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.1)
    return True


def _rename(src: Path, dst: Path) -> None:
    deadline = time.monotonic() + RENAME_LIMIT_S
    while True:
        try:
            src.rename(dst)
            return
        except OSError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.25)


def _copy(src: Path, dst: Path) -> None:
    if sys.platform == "darwin":
        _run(["ditto", str(src), str(dst)], 300)
    else:
        shutil.copytree(src, dst, symlinks=True)


def _open(app: Path, args: list[str]) -> None:
    if sys.platform == "darwin":
        # Through `open`, so macOS treats it as started by the user, with its own permissions.
        override = os.environ.get(settings.SETTINGS_DIR_ENV)
        env = ["--env", f"{settings.SETTINGS_DIR_ENV}={override}"] if override else []
        _run(["/usr/bin/open", "-n", *env, str(app), "--args", *args], 60)
    else:
        _spawn([str(exe_in(app)), *args])


def _came_up(marker: Path) -> tuple[bool, int | None]:
    """Wait for the new app's sign of life: (is it up?, its pid)."""
    deadline = time.monotonic() + START_LIMIT_S
    pid = None
    while time.monotonic() < deadline:
        try:
            words = marker.read_text(encoding="utf-8").split()
        except OSError:
            words = []
        if words and words[0].isdigit():
            pid = int(words[0])
            if words[-1] == "up":
                return True, pid
            if not _alive(pid):
                return False, None
        time.sleep(0.1)
    return False, pid


def finish_update(
    target: Path, pid: int, staged: Path, open_app: Callable[[Path, list[str]], None] = _open
) -> bool:
    """Swap `staged` in for `target` once process `pid` is gone. True if the new app is running."""
    log.info("Updating %s to %s", target, __version__)
    new, old, marker = _beside(target, "new"), _beside(target, "old"), work_dir() / "started.txt"
    try:
        if not _wait(lambda: not _alive(pid), QUIT_LIMIT_S):
            log.error("The old app is still running; giving up")
            return False
        try:
            _remove(new)
            _remove(old)
            marker.unlink(missing_ok=True)
            _copy(staged, new)
            _rename(target, old)
        except Exception:
            log.exception("Couldn't put the new version in place")
            _remove(new)
            open_app(target, [UPDATE_FAILED])
            return False
        try:
            _rename(new, target)
            open_app(target, [AFTER_UPDATE, str(marker)])
            up, new_pid = _came_up(marker)
        except Exception:
            log.exception("Couldn't open the new version")
            up, new_pid = False, None
        if up:
            log.info("Updated to %s", __version__)
            _remove(old)
            return True
        log.error("The new version didn't come up; putting the old one back")
        if new_pid is not None:
            try:
                os.kill(new_pid, signal.SIGTERM if sys.platform == "win32" else signal.SIGKILL)
            except OSError:
                pass
        if target.exists():
            _rename(target, new)
        _rename(old, target)
        _remove(new)
        open_app(target, [UPDATE_FAILED])
        return False
    finally:
        _lock().unlink(missing_ok=True)


def finish_update_main(target: str, pid: str) -> int:
    settings.log_dir().mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        handlers=[logging.FileHandler(settings.log_dir() / LOG_NAME, encoding="utf-8")],
        force=True,
    )
    staged = installed_app()
    try:
        return 0 if staged and finish_update(Path(target), int(pid), staged) else 1
    except Exception:
        log.exception("The update failed")
        return 1


# ---- in the freshly opened app ----------------------------------------------------


def started(argv: list[str]) -> Callable[[], None]:
    """Call early in the app, once logging works. Call the result once the window is up."""
    if len(argv) == 3 and argv[1] == AFTER_UPDATE:
        marker = Path(argv[2])
        marker.write_text(f"{os.getpid()} starting", encoding="utf-8")
        return lambda: marker.write_text(f"{os.getpid()} up", encoding="utf-8") and None
    try:
        clean_up()
    except Exception:  # leftovers must never keep the app from opening
        log.exception("Couldn't clean up after an earlier update")
    return lambda: None
