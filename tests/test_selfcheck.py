"""The check CI runs inside the packaged app, minus Bluetooth and the network."""

from __future__ import annotations

import os
import subprocess
import sys


def test_self_check_passes(tmp_path):
    code = (
        "import sys; from pathlib import Path; from trainer import selfcheck\n"
        "async def skipped(*_): return 'skipped'\n"
        "selfcheck._check_bluetooth = selfcheck._check_updates = skipped\n"
        "sys.exit(selfcheck.main(Path(sys.argv[1])))"
    )
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    done = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path)], env=env, capture_output=True, text=True
    )
    report = (tmp_path / "report.txt").read_text(encoding="utf-8")
    assert done.returncode == 0 and report.endswith("PASSED\n"), report + done.stderr
    assert (tmp_path / "library.png").exists() and (tmp_path / "ride.png").exists()
