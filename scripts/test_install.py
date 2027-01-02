"""Run install.sh or install.ps1 the way the README says, on a packaged build (used by CI).

    uv run python scripts/test_install.py <.dmg or .zip> <its version>

Really installs the app, replacing one that's there, and leaves it installed.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from local_release import local_release

from trainer import updater

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = sys.platform == "win32"


def install(url: str) -> int:
    env = {**os.environ, "INDOOR_TRAINER_RELEASE_URL": url, "INDOOR_TRAINER_NO_OPEN": "1"}
    if WINDOWS:
        command = f"Get-Content -Raw '{ROOT / 'install.ps1'}' | iex"
        return subprocess.run(["powershell", "-NoProfile", "-Command", command], env=env).returncode
    with (ROOT / "install.sh").open() as script:
        return subprocess.run(["/bin/bash"], stdin=script, env=env).returncode


def check(app: Path, version: str) -> None:
    exe = updater.exe_in(app)
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "version.txt"
        subprocess.run([str(exe), "--version-check", str(report)], check=True, timeout=180)
        assert report.read_text(encoding="utf-8") == version
    if WINDOWS:
        assert not os.path.exists(f"{exe}:Zone.Identifier"), "marked as downloaded from the internet"
        shortcut = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Indoor Trainer.lnk"
        assert shortcut.exists(), "no Start menu shortcut"
    else:
        marks = subprocess.run(["xattr", "-r", str(app)], capture_output=True, text=True).stdout
        assert "com.apple.quarantine" not in marks
        subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)
    assert updater.blocked_reason(app) is None, "installed where it can't update itself"
    left = [p.name for p in app.parent.iterdir() if p.name.startswith(".Indoor")]
    assert not left, left


def main() -> None:
    archive, version = Path(sys.argv[1]).resolve(), sys.argv[2]
    programs = Path(os.environ["LOCALAPPDATA"]) / "Programs" if WINDOWS else Path("/Applications")
    app = programs / (updater.NAME if WINDOWS else f"{updater.NAME}.app")
    with local_release(archive, version) as url:
        for _ in range(2):  # a fresh install, then over the top of it
            assert install(url) == 0
            check(app, version)
    with local_release(archive, version, damaged=True) as url:
        assert install(url) != 0, "installed a damaged download"
        check(app, version)
    print(f"PASSED: {app}")


if __name__ == "__main__":
    main()
