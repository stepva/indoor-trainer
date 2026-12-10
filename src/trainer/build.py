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


def main() -> None:
    try:
        import PyInstaller.__main__
    except ImportError:
        sys.exit("PyInstaller isn't installed. Run `uv sync` (it's in the dev group).")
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
