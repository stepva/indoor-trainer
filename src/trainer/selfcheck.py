"""Check that a packaged build works on a machine with no trainer (used by CI).

    "Indoor Trainer.exe" --self-check <folder>
    "Indoor Trainer.app/Contents/MacOS/Indoor Trainer" --self-check <folder>

Imports templates, writes and reads back a FIT file, opens the real window and starts a Bluetooth
scan, all on throwaway data. Writes report.txt and screenshots to the folder; exit code 0 = passed.
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

from . import __version__


async def _check_bluetooth() -> str:
    from bleak import BleakClient
    from bleak.exc import BleakBluetoothNotAvailableError

    from .ble.ftms import FtmsClient

    BleakClient("00:11:22:33:44:55")  # loads the OS backend for connections
    try:
        # macOS never answers while its permission prompt is open, and CI has nobody to click it.
        limit = 15 if sys.platform == "darwin" else None
        found = await asyncio.wait_for(FtmsClient.scan(timeout=2.0), limit)
    except TimeoutError:
        return "loaded, but macOS didn't answer (permission prompt?)"
    except BleakBluetoothNotAvailableError as exc:
        return f"loaded, but this machine has no usable Bluetooth ({exc.args[0]})"
    return f"scan worked, {len(found)} trainer(s)"


async def _check_updates(window) -> str:
    from PySide6.QtNetwork import QSslSocket

    from . import updates

    assert QSslSocket.supportsSsl(), "no TLS, so update checks can't work"
    answered = asyncio.Event()
    checker = updates.UpdateChecker(answered.set, parent=window)
    checker.start("0")  # older than any release, so development builds ask too
    try:
        await asyncio.wait_for(answered.wait(), updates.TIMEOUT_MS / 1000 + 2)
    except TimeoutError:
        return "no answer from GitHub (offline or rate limited?)"
    return "GitHub answered"


async def _run(out: Path, data: Path, report: list[str]) -> None:
    from .recording.fit_writer import write_fit
    from .recording.recorder import Record
    from .recording.results import ftp_from_fit
    from .ui.main_window import MainWindow
    from .workout.library import WorkoutLibrary

    report.append(f"version: {__version__}")

    rides, workouts = data / "Rides", data / "Workouts"
    rides.mkdir()
    library = WorkoutLibrary(workouts)
    examples = library.available_examples()
    assert examples, "no bundled workout templates"
    library.import_examples(examples)
    report.append(f"templates: {len(examples)}")

    records = [
        Record(t_s=float(t), power_w=200, cadence_rpm=90, speed_kph=30.0, hr_bpm=140, distance_m=t * 8.3,
               target_w=200, step_idx=0)
        for t in range(1, 61)
    ]  # fmt: skip
    fit = rides / "check.fit"
    write_fit(out_path=fit, workout=examples[0], started_at_unix=time.time(), records=records, ftp_w=250)
    assert ftp_from_fit(fit) == 250, "FIT file didn't read back"
    report.append("fit: ok")

    window = MainWindow(workouts_dir=workouts, rides_dir=rides)
    window.show()
    await asyncio.sleep(1)
    window.grab().save(str(out / "library.png"))
    window._open_ride(examples[0])
    await asyncio.sleep(1)
    window.grab().save(str(out / "ride.png"))
    report.append("window: ok")

    report.append(f"bluetooth: {await _check_bluetooth()}")
    report.append(f"updates: {await _check_updates(window)}")
    window.close()


async def _update(out: Path, url: str, report: list[str]) -> None:
    """--self-update: install the release described at `url` the way the Update button does."""
    from . import settings
    from .ui.main_window import MainWindow

    # Not in the temporary folder: the new version starts with these after this process is gone.
    os.environ["TRAINER_SETTINGS_DIR"] = str(out / "settings")
    settings.set_rides_dir(out / "Rides")
    settings.set_workouts_dir(out / "Workouts")
    settings.set_check_updates(False)
    window = MainWindow(workouts_dir=out / "Workouts", rides_dir=out / "Rides")
    window.show()
    notice = window.library_view.update_notice
    notice.updater.url = url
    notice.updater.quit = lambda: None  # this process ends by itself
    notice.update_btn.click()
    while notice.updater.state in ("downloading", "preparing"):
        await asyncio.sleep(0.2)
    assert notice.updater.state == "ready", notice.updater.error
    window.grab().save(str(out / "ready.png"))
    notice.restart_btn.click()
    assert notice.updater.state == "ready", notice.updater.error
    report.append(f"from {__version__} to {notice.updater.version}: handed over")


def main(out: Path, update_url: str | None = None) -> int:
    out.mkdir(parents=True, exist_ok=True)
    report: list[str] = []
    ok = False
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        os.environ["TRAINER_SETTINGS_DIR"] = tmp  # never the user's real settings
        try:
            import qasync

            from .app import make_app

            app = make_app()
            app.setQuitOnLastWindowClosed(False)
            loop = qasync.QEventLoop(app)
            asyncio.set_event_loop(loop)
            with loop:
                if update_url:
                    loop.run_until_complete(asyncio.wait_for(_update(out, update_url, report), 300))
                else:
                    loop.run_until_complete(asyncio.wait_for(_run(out, Path(tmp), report), 60))
            ok = True
        except Exception:
            report.append(traceback.format_exc())
    report.append("PASSED" if ok else "FAILED")
    (out / "report.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    if sys.stdout:  # None in a windowed build
        print("\n".join(report))
    return 0 if ok else 1
