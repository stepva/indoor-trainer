"""A stand-in for GitHub's latest release, serving one packaged build from this computer."""

from __future__ import annotations

import hashlib
import json
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *_args) -> None: ...


@contextmanager
def local_release(archive: Path, version: str, *, damaged: bool = False) -> Iterator[str]:
    """Yields the address that answers like GitHub's releases/latest. `damaged`: wrong checksum."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        answers = ThreadingHTTPServer(("127.0.0.1", 0), partial(_Quiet, directory=tmp))
        files = ThreadingHTTPServer(("127.0.0.1", 0), partial(_Quiet, directory=archive.parent))
        for server in (answers, files):
            threading.Thread(target=server.serve_forever, daemon=True).start()
        sha256 = "0" * 64 if damaged else hashlib.sha256(archive.read_bytes()).hexdigest()
        asset = {
            "name": archive.name,
            "label": None,  # GitHub's answer has nulls too
            "browser_download_url": f"http://127.0.0.1:{files.server_port}/{archive.name}",
            "size": archive.stat().st_size,
            "digest": f"sha256:{sha256}",
        }
        other = {**asset, "name": "something-else.txt"}
        release = {"tag_name": f"v{version}", "body": None, "assets": [other, asset]}
        (Path(tmp) / "release.json").write_text(json.dumps(release))
        try:
            yield f"http://127.0.0.1:{answers.server_port}/release.json"
        finally:
            for server in (answers, files):
                server.shutdown()
                server.server_close()
