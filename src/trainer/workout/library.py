"""On-disk workout library: one JSON file per workout in `workouts/`."""

from __future__ import annotations

import json
import logging
import re
import sys
import time
from pathlib import Path

from .model import Workout

log = logging.getLogger(__name__)

if getattr(sys, "frozen", False):  # PyInstaller build: bundled next to the code
    EXAMPLES_DIR = Path(sys._MEIPASS) / "workout-examples"
else:
    EXAMPLES_DIR = Path(__file__).resolve().parents[3] / "workout-examples"


def _slug(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower()
    return s or "workout"


def _file_created(p: Path) -> float:
    """File creation time (macOS birth time; mtime elsewhere), 0 if missing."""
    try:
        st = p.stat()
    except OSError:
        return 0.0
    return getattr(st, "st_birthtime", st.st_mtime)


def _stored_created(p: Path) -> float | None:
    try:
        value = json.loads(p.read_text()).get("created_at")
    except (OSError, ValueError, AttributeError):
        return None
    return float(value) if isinstance(value, (int, float)) else None


def match_workout(workouts: list[Workout], name: str) -> Workout | None:
    """The workout a ride was recorded with: same name ignoring case, else same slug
    (rides imported from FIT files only know the slug from the file name)."""
    wanted = name.strip().lower()
    for w in workouts:
        if w.name.strip().lower() == wanted:
            return w
    slug = _slug(name)
    return next((w for w in workouts if _slug(w.name) == slug), None)


class WorkoutLibrary:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.skipped: list[tuple[str, str]] = []  # (file name, reason) from the last list()

    def list(self) -> list[Workout]:
        out: list[Workout] = []
        self.skipped = []
        for p in sorted(self.root.glob("*.json")):
            try:
                out.append(Workout.from_dict(json.loads(p.read_text())))
            except Exception as exc:
                self.skipped.append((p.name, str(exc)))
                log.warning(
                    "Skipping workout %s: %s. Regenerate it with targets as %% of FTP "
                    "(see 'Workout format' in docs/advanced.md).",
                    p.name,
                    exc,
                )
                continue
        return out

    def path_for(self, w: Workout) -> Path:
        return self.root / f"{_slug(w.name)}.json"

    def created_at(self, w: Workout) -> float:
        """The stored creation time, else the file's (for files saved before the field existed)."""
        if w.created_at is not None:
            return w.created_at
        return _file_created(self.path_for(w))

    def save(self, w: Workout, *, old_name: str | None = None) -> Path:
        if w.created_at is None:
            # Edits and renames arrive without the field; keep the original file's time.
            prev = self.root / f"{_slug(old_name or w.name)}.json"
            w.created_at = _stored_created(prev) or _file_created(prev) or time.time()
        if old_name and old_name != w.name:
            old_path = self.root / f"{_slug(old_name)}.json"
            if old_path.exists():
                old_path.unlink()
        p = self.path_for(w)
        p.write_text(json.dumps(w.to_dict(), indent=2))
        return p

    def delete(self, w: Workout) -> None:
        p = self.path_for(w)
        if p.exists():
            p.unlink()

    def available_examples(self) -> list[Workout]:
        """Bundled examples that don't already have a file in this library."""
        out: list[Workout] = []
        for p in sorted(EXAMPLES_DIR.glob("*.json")):
            try:
                w = Workout.from_dict(json.loads(p.read_text()))
            except Exception as exc:
                log.warning("Skipping example %s: %s", p.name, exc)
                continue
            if not self.path_for(w).exists():
                out.append(w)
        return out

    def import_examples(self, workouts: list[Workout]) -> None:
        now = time.time()
        for w in workouts:
            w.created_at = now
            self.save(w)
