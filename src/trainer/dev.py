"""Dev launcher: run the app and restart it whenever a source file changes.

    uv run trainer-dev

Restarts on saved .py changes under src/, or when the app exits with
RESTART_EXIT_CODE (Cmd+R inside the app). Closing the window stops the
launcher.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

RESTART_EXIT_CODE = 75
ENV_FLAG = "TRAINER_DEV"

SRC = Path(__file__).resolve().parents[1]


def _start(env: dict[str, str]) -> subprocess.Popen:
    print("[dev] starting app…", flush=True)
    return subprocess.Popen([sys.executable, "-m", "trainer.app"], env=env)


def _stop(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def main() -> None:
    try:
        from watchfiles import PythonFilter, watch
    except ImportError:
        sys.exit("trainer-dev needs the dev dependencies: run `uv sync`.")

    env = {**os.environ, ENV_FLAG: "1"}

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # still stop the child
    proc = _start(env)
    reported = False
    try:
        for changes in watch(
            SRC,
            watch_filter=PythonFilter(),
            debounce=300,
            rust_timeout=500,
            yield_on_timeout=True,
        ):
            code = proc.poll()
            if code == 0:
                print("[dev] app closed, exiting.", flush=True)
                return
            if changes:
                names = ", ".join(sorted({Path(p).name for _, p in changes}))
                print(f"[dev] changed: {names}; restarting…", flush=True)
            elif code == RESTART_EXIT_CODE:
                print("[dev] restart requested…", flush=True)
            else:
                if code is not None and not reported:
                    print(f"[dev] app exited with code {code}; waiting for a change.", flush=True)
                    reported = True
                continue
            _stop(proc)
            reported = False
            proc = _start(env)
    except KeyboardInterrupt:
        pass
    finally:
        _stop(proc)


if __name__ == "__main__":
    main()
