"""Let an installed app really update itself from a local server (used by CI).

    uv run python scripts/test_update.py <installed app> <new .dmg or .zip> <new version>

<installed app> is replaced. Needs packaged builds from `uv run trainer-build`.
"""

from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from trainer import settings, updater


def main() -> None:
    app, archive, version = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), sys.argv[3]
    exe = updater.exe_in(app)
    update_log = settings.log_dir() / updater.LOG_NAME
    update_log.unlink(missing_ok=True)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        out = Path(tmp)
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=archive.parent)
        )
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}"
        release = archive.parent / "release.json"
        asset = {
            "name": archive.name,
            "browser_download_url": f"{base}/{archive.name}",
            "size": archive.stat().st_size,
            "digest": "sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest(),
        }
        release.write_text(json.dumps({"tag_name": f"v{version}", "assets": [asset]}))

        # Started inside its own folder, as a double click does on Windows.
        subprocess.run(
            [str(exe), "--self-update", str(out), f"{base}/release.json"], cwd=exe.parent, timeout=400
        )
        print((out / "report.txt").read_text(encoding="utf-8"))
        release.unlink()

        deadline = time.monotonic() + 240
        text = ""
        while time.monotonic() < deadline and "Updated to" not in text and "ERROR" not in text:
            time.sleep(0.5)
            text = update_log.read_text(encoding="utf-8") if update_log.exists() else ""
        time.sleep(3)  # let it finish tidying up
        print(update_log.read_text(encoding="utf-8") if update_log.exists() else "no update log")
        marker = (updater.work_dir() / "started.txt").read_text(encoding="utf-8").split()
        assert marker[1] == "up" and updater._alive(int(marker[0])), marker
        os.kill(int(marker[0]), signal.SIGTERM)

        assert f"Updated to {version}" in text, "the update didn't finish"
        found = out / "version.txt"
        subprocess.run([str(exe), "--version-check", str(found)], check=True, timeout=120)
        assert found.read_text(encoding="utf-8") == version
        left = [p.name for p in app.parent.iterdir() if p.name.startswith(".Indoor")]
        assert not left, left
    print(f"PASSED: {app} is now {version}")


if __name__ == "__main__":
    main()
