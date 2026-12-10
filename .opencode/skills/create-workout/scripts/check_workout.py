"""Validate a workout JSON file and print a summary, or print the current FTP.

Run from the project root:
    uv run python .opencode/skills/create-workout/scripts/check_workout.py --ftp
    uv run python .opencode/skills/create-workout/scripts/check_workout.py workouts/<slug>.json

Read-only: never modifies settings or the workout file.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "src"))

from trainer import settings  # noqa: E402
from trainer.ui.theme import ZONE_COLORS  # noqa: E402
from trainer.workout.library import _slug  # noqa: E402
from trainer.workout.model import Workout  # noqa: E402

ZONE_NAMES = ["Z1", "Z2", "Z3", "Z4", "Z5", "Z6", "Z7"]
MIN_TARGET_W = 30  # the ride screen floors ERG targets at 30 W


def zone_index(pct: float) -> int:
    for i, (_, ceiling) in enumerate(ZONE_COLORS):
        if pct < ceiling:
            return i
    return len(ZONE_COLORS) - 1


def fmt(secs: int) -> str:
    return f"{secs // 60}:{secs % 60:02d}"


def check(path: Path, ftp: int) -> int:
    raw = json.loads(path.read_text())
    errors: list[str] = []
    warnings: list[str] = []

    for key in raw:
        if key not in ("format", "name", "ftp_test", "steps"):
            warnings.append(f"unknown workout key '{key}' (ignored by the app)")
    try:
        w = Workout.from_dict(raw)
    except (TypeError, ValueError) as exc:
        print(f"ERROR: cannot load workout: {exc}")
        return 1

    if not w.steps:
        errors.append("workout has no steps")
    if path.stem != _slug(w.name):
        warnings.append(f"file name should be '{_slug(w.name)}.json' to match the name")

    zone_secs = [0] * len(ZONE_NAMES)
    rows = []
    for i, s in enumerate(w.steps, 1):
        where = f"step {i} ({s.label or s.kind})"
        if s.kind not in ("steady", "ramp", "free"):
            errors.append(f"{where}: unknown kind '{s.kind}'")
            continue
        if s.duration_s <= 0:
            errors.append(f"{where}: duration_s must be > 0")
        to_w = lambda pct: round(pct * ftp / 100)  # noqa: E731
        if s.kind == "steady":
            if not s.target_pct:
                errors.append(f"{where}: steady step needs target_pct")
            elif to_w(s.target_pct) < MIN_TARGET_W:
                warnings.append(f"{where}: target {to_w(s.target_pct)} W is under the {MIN_TARGET_W} W floor")
            target = f"{s.target_pct:g}% ({to_w(s.target_pct or 0)} W)"
            mid = s.target_pct or 0
        elif s.kind == "ramp":
            if s.ramp_from_pct is None or s.ramp_to_pct is None:
                errors.append(f"{where}: ramp step needs ramp_from_pct and ramp_to_pct")
            a, b = s.ramp_from_pct or 0, s.ramp_to_pct or 0
            target = f"{a:g} -> {b:g}% ({to_w(a)}-{to_w(b)} W)"
            mid = (a + b) / 2
        else:
            target = "free (no ERG)"
            mid = 0
        for field in ("target_pct", "ramp_from_pct", "ramp_to_pct"):
            v = getattr(s, field)
            if v is not None and not 0 < v <= 300:
                warnings.append(f"{where}: {field}={v} looks wrong (percent of FTP, e.g. 88)")
        if s.kind != "free" and mid > 0:
            z = zone_index(mid)
            zone_secs[z] += s.duration_s
            zone = ZONE_NAMES[z]
        else:
            zone = "-"
        rows.append((i, s.kind, fmt(s.duration_s), target, zone, s.label))

    if (
        w.steps
        and w.steps[-1].kind == "ramp"
        and w.steps[-1].ramp_to_pct
        and w.steps[-1].ramp_to_pct > (w.steps[-1].ramp_from_pct or 0)
    ):
        warnings.append("last step ramps up; '-> Cooldown' jumps to the last step, so end on an easy step")

    print(f"{w.name}  ·  {fmt(w.total_duration_s)} total  ·  FTP used: {ftp} W  ·  ftp_test={w.ftp_test}")
    print(f"{'#':>2}  {'kind':<7} {'time':>6}  {'target':<24} zone  label")
    for r in rows:
        print(f"{r[0]:>2}  {r[1]:<7} {r[2]:>6}  {r[3]:<24} {r[4]:<4}  {r[5]}")
    total = sum(zone_secs) or 1
    print(
        "Time in zone: "
        + ", ".join(f"{n} {fmt(s)} ({s * 100 // total}%)" for n, s in zip(ZONE_NAMES, zone_secs) if s)
    )
    for m in warnings:
        print(f"WARN: {m}")
    for m in errors:
        print(f"ERROR: {m}")
    return 1 if errors else 0


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[1] == "--ftp":
        print(settings.get_ftp())
        return 0
    if len(argv) != 2:
        print(__doc__)
        return 2
    return check(Path(argv[1]), settings.get_ftp())


if __name__ == "__main__":
    sys.exit(main(sys.argv))
