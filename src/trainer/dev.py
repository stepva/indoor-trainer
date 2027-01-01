"""Dev launcher: run the app and restart it whenever a source file changes.

    uv run trainer-dev

Restarts once saved .py changes under src/ have settled for QUIET_S, or when the app exits with
RESTART_EXIT_CODE (Cmd+R inside the app). Closing the window stops the
launcher.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

RESTART_EXIT_CODE = 75
ENV_FLAG = "TRAINER_DEV"
# Restart only after this long without another save, so a burst of edits causes one restart.
# Not done with watchfiles' own options: its `debounce` is a maximum, and a long `step` delays Cmd+R.
QUIET_S = 2.0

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
    changed: set[str] = set()
    last_change = 0.0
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
                changed |= {Path(p).name for _, p in changes}
                last_change = time.monotonic()
            if code == RESTART_EXIT_CODE:
                print("[dev] restart requested…", flush=True)
            elif changed and time.monotonic() - last_change >= QUIET_S:
                print(f"[dev] changed: {', '.join(sorted(changed))}; restarting…", flush=True)
            else:
                if code is not None and not reported:
                    print(f"[dev] app exited with code {code}; waiting for a change.", flush=True)
                    reported = True
                continue
            _stop(proc)
            reported = False
            changed.clear()
            proc = _start(env)
    except KeyboardInterrupt:
        pass
    finally:
        _stop(proc)


if __name__ == "__main__":
    main()
