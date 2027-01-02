"""Application entry point: wire Qt + asyncio (qasync) and open the main window."""

from __future__ import annotations

import asyncio
import logging
import sys

import qasync
from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from . import settings, updater
from .icon import make_icon
from .ui import theme
from .ui.main_window import MainWindow
from .updates import UpdateChecker

APP_NAME = "Indoor Trainer"


def make_app() -> QApplication:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setWindowIcon(make_icon())
    app.setStyle("Fusion")

    f = QFont()
    f.setPointSize(13)
    app.setFont(f)
    app.setStyleSheet(theme.QSS)
    return app


def main() -> None:
    settings.migrate_legacy_dirs()
    workouts_dir = settings.get_workouts_dir()
    rides_dir = settings.get_rides_dir()

    # Log to the terminal AND a rotating file, so crashes leave evidence
    # even after the terminal is gone.
    from logging.handlers import RotatingFileHandler

    log_dir = settings.log_dir()
    log_dir.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(log_dir / settings.LOG_FILE_NAME, maxBytes=1_000_000, backupCount=3)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(), file_handler],
        force=True,  # fit_tool adds a root handler on import, which would make this a no-op
    )

    def _log_uncaught(exc_type, exc, tb):
        logging.getLogger("trainer").critical("Uncaught exception", exc_info=(exc_type, exc, tb))
        sys.__excepthook__(exc_type, exc, tb)

    sys.excepthook = _log_uncaught

    window_is_up = updater.started(sys.argv)
    app = make_app()

    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)

    window = MainWindow(workouts_dir=workouts_dir, rides_dir=rides_dir)
    window.show()
    notice = window.update_notice
    UpdateChecker(notice.refresh, parent=window).start()
    if updater.UPDATE_FAILED in sys.argv:
        notice.updater.fail("The update didn't work, so your previous version was put back.")
        QTimer.singleShot(500, notice.open_panel)
    QTimer.singleShot(1000, window_is_up)

    with loop:
        loop.run_forever()

    if app.property("dev_restart"):
        from .dev import RESTART_EXIT_CODE

        sys.exit(RESTART_EXIT_CODE)


if __name__ == "__main__":
    main()
