# PyInstaller spec, built by `uv run trainer-build` (src/trainer/build.py)
# Builds dist/Cranker.app (macOS) or dist/Cranker/ (Windows). Must be built on each OS.
import sys
from pathlib import Path

from trainer import APP_NAME, __version__

ROOT = Path(SPECPATH).parent
# Written by trainer-build before PyInstaller runs; skipped if you run the spec directly.
ICON_DIR = ROOT / "build" / "icon"
ICNS = ICON_DIR / f"{APP_NAME}.icns"
ICO = ICON_DIR / f"{APP_NAME}.ico"

a = Analysis(
    [str(ROOT / "packaging" / "launch.py")],
    pathex=[str(ROOT / "src")],
    datas=[(str(ROOT / "workout-examples"), "workout-examples")],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    console=False,
    icon=str(ICO) if sys.platform == "win32" and ICO.exists() else None,
)
coll = COLLECT(exe, a.binaries, a.datas, name=APP_NAME)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name=f"{APP_NAME}.app",
        bundle_identifier="com.indoor-trainer.app",  # from before the app was called Cranker
        icon=str(ICNS) if ICNS.exists() else None,
        version=__version__,
        info_plist={
            "CFBundleVersion": __version__,
            # Without this macOS kills the app the moment it touches Bluetooth.
            "NSBluetoothAlwaysUsageDescription": (
                f"{APP_NAME} uses Bluetooth to connect to your smart trainer "
                "and heart rate monitor."
            ),
            "NSHighResolutionCapable": True,
        },
    )
