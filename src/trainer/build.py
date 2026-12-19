"""Build the standalone app with PyInstaller (needs the `dev` group).

    uv run trainer-build

Output: dist/Indoor Trainer.app on macOS, dist/Indoor Trainer/ on Windows.
Must be run on the OS you're building for.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "packaging" / "indoor-trainer.spec"
# Generated from trainer.icon each build (build/ is gitignored); the spec picks these up.
ICON_DIR = ROOT / "build" / "icon"


def _write_icons() -> None:
    from .icon import write_icns, write_ico

    if sys.platform == "darwin":
        write_icns(ICON_DIR / "Indoor Trainer.icns")
    elif sys.platform == "win32":
        write_ico(ICON_DIR / "Indoor Trainer.ico")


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
            str(ROOT / "dist"),
            "--workpath",
            str(ROOT / "build"),
        ]
    )


if __name__ == "__main__":
    main()
