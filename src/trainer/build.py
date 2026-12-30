"""Build the standalone app with PyInstaller (needs the `dev` group).

    uv run trainer-build

Output: dist/Indoor Trainer.app plus dist/Indoor-Trainer-<version>.dmg (drag-to-Applications
installer) on macOS, dist/Indoor Trainer/ plus dist/Indoor-Trainer-<version>-windows.zip on Windows. Must be run on the OS you're building for.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import __version__

NAME = "Indoor Trainer"
ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / "dist"
SPEC = ROOT / "packaging" / "indoor-trainer.spec"
# Generated from trainer.icon each build (build/ is gitignored); the spec picks these up.
ICON_DIR = ROOT / "build" / "icon"


def _write_icons() -> None:
    from .icon import write_icns, write_ico

    if sys.platform == "darwin":
        write_icns(ICON_DIR / "Indoor Trainer.icns")
    elif sys.platform == "win32":
        write_ico(ICON_DIR / "Indoor Trainer.ico")


def _write_dmg(app: Path) -> Path:
    """Wrap the .app in a compressed disk image showing it next to an Applications shortcut."""
    dmg = DIST / f"{NAME.replace(' ', '-')}-{__version__}.dmg"
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / NAME
        stage.mkdir()
        # ditto keeps the bundle's symlinks, permissions and code signature intact.
        subprocess.run(["ditto", str(app), str(stage / app.name)], check=True)
        (stage / "Applications").symlink_to("/Applications")
        subprocess.run(
            [
                "hdiutil", "create",
                "-volname", NAME,
                "-srcfolder", str(stage),
                "-format", "UDZO",
                "-ov",
                str(dmg),
            ],
            check=True,
        )  # fmt: skip
    return dmg


def _write_zip(folder: Path) -> Path:
    """Zip the Windows app folder, keeping the folder so it unpacks to one place."""
    base = DIST / f"{NAME.replace(' ', '-')}-{__version__}-windows"
    return Path(shutil.make_archive(str(base), "zip", root_dir=folder.parent, base_dir=folder.name))


def main() -> None:
    try:
        import PyInstaller.__main__
    except ImportError:
        sys.exit("PyInstaller isn't installed. Run `uv sync` (it's in the dev group).")
    _write_icons()
    PyInstaller.__main__.run(
        [
            str(SPEC),
            "--noconfirm",
            "--distpath",
            str(DIST),
            "--workpath",
            str(ROOT / "build"),
        ]
    )
    if sys.platform == "darwin" and shutil.which("hdiutil"):
        dmg = _write_dmg(DIST / f"{NAME}.app")
        print(f"Disk image: {dmg}")
    elif sys.platform == "win32":
        print(f"Zip: {_write_zip(DIST / NAME)}")


if __name__ == "__main__":
    main()
