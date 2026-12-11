"""Application entry point: wire Qt + asyncio (qasync) and open the main window."""

from __future__ import annotations

import asyncio
import logging
import sys

import qasync
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap, QPolygonF
from PySide6.QtWidgets import QApplication

from . import settings
from .ui import theme
from .ui.main_window import MainWindow

APP_NAME = "Indoor Trainer"


def _make_icon() -> QIcon:
    size = 512
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#1f2937"))
    p.drawRoundedRect(QRectF(32, 32, size - 64, size - 64), 100, 100)
    # Lightning bolt
    bolt = QPolygonF(
        [
            QPointF(290, 80),
            QPointF(150, 290),
            QPointF(240, 290),
            QPointF(210, 435),
            QPointF(365, 215),
            QPointF(270, 215),
        ]
    )
    p.setBrush(QColor("#f59e0b"))
    p.drawPolygon(bolt)
    p.end()
    return QIcon(pix)


def main() -> None:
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

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setWindowIcon(_make_icon())
    app.setStyle("Fusion")

    f = QFont()
    f.setPointSize(13)
    app.setFont(f)
    app.setStyleSheet(theme.QSS)

    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)

    window = MainWindow(workouts_dir=workouts_dir, rides_dir=rides_dir)
    window.show()

    with loop:
        loop.run_forever()

    if app.property("dev_restart"):
        from .dev import RESTART_EXIT_CODE

        sys.exit(RESTART_EXIT_CODE)


if __name__ == "__main__":
    main()
