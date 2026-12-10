# PyInstaller spec, built by `uv run trainer-build` (src/trainer/build.py)
# Builds dist/Indoor Trainer.app (macOS) or dist/Indoor Trainer/ (Windows). Must be built on each OS.
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
NAME = "Indoor Trainer"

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
    name=NAME,
    console=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name=NAME)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name=f"{NAME}.app",
        bundle_identifier="com.indoor-trainer.app",
        info_plist={
            # Without this macOS kills the app the moment it touches Bluetooth.
            "NSBluetoothAlwaysUsageDescription": (
                "Indoor Trainer uses Bluetooth to connect to your smart trainer "
                "and heart rate monitor."
            ),
            "NSHighResolutionCapable": True,
        },
    )
