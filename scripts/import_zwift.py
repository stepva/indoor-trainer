"""Bring past Zwift rides into the app's history.

    uv run python scripts/import_zwift.py [folder]          # preview, changes nothing
    uv run python scripts/import_zwift.py [folder] --write  # import

Reads the FIT files Zwift keeps on this computer and saves each ride again in our own FIT
format in your current rides folder, so the app needs no special handling for them. Zwift's
files are only read. Rides that were already imported are skipped, so it's safe to run again.
"""

from __future__ import annotations

import argparse
import logging
import shutil
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

from fit_tool.field import Field

from trainer import settings
from trainer.recording.fit_writer import write_fit
from trainer.recording.recorder import Record
from trainer.recording.results import ResultsLog, _records_from_fit, summarize
from trainer.workout.model import Workout

ZWIFT_DIR = Path.home() / "Documents" / "Zwift" / "Activities"
NAME = "Zwift ride"
MIN_SECONDS = 300


def _read_strings(self: Field, raw: bytes) -> None:
    # Zwift leaves junk bytes after the end of its text fields, which fit_tool refuses to decode.
    self.encoded_values = [s for s in raw.decode("utf-8", "replace").split("\0")[:-1] if s]


@dataclass
class Ride:
    source: Path
    started_at_unix: float
    records: list[Record]

    @property
    def fit_name(self) -> str:
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(self.started_at_unix))
        return f"{stamp}__zwift-ride.fit"


def clean(records: list[Record]) -> list[Record]:
    """One record per second ridden: pauses closed up, and a heart rate of 0 means no sensor."""
    start_m = records[0].distance_m
    return [
        replace(r, t_s=float(i), hr_bpm=r.hr_bpm or None, distance_m=r.distance_m - start_m)
        for i, r in enumerate(records, start=1)
    ]


def scan(folder: Path) -> Iterator[Ride | tuple[Path, str]]:
    """Each FIT file as a Ride, or as (file, why it's skipped)."""
    Field.read_strings_from_bytes = _read_strings
    for path in sorted(folder.glob("*.fit")):
        if path.name == "inProgressActivity.fit":
            yield path, "Zwift's temporary copy"
            continue
        try:
            records, started = _records_from_fit(path)
        except Exception as exc:
            yield path, "empty" if "no record messages" in str(exc) else f"unreadable ({exc})"
            continue
        if len(records) < MIN_SECONDS:
            yield path, f"only {len(records)} s long"
        elif not any(r.power_w for r in records):
            yield path, "no power data"
        else:
            yield Ride(path, started, clean(records))


def save(ride: Ride, rides_dir: Path, results_log: ResultsLog) -> None:
    out = rides_dir / ride.fit_name
    # Written under another name first, so an interrupted run can't leave half a ride behind.
    tmp = out.with_suffix(".tmp")
    write_fit(
        out_path=tmp, workout=Workout(name=NAME), started_at_unix=ride.started_at_unix, records=ride.records
    )
    tmp.replace(out)
    result = summarize(NAME, ride.started_at_unix, ride.records, ftp_test=False)
    result.fit_file = out.name
    results_log.append(result)


def run(folder: Path, rides_dir: Path, write: bool) -> int:
    """Preview or import everything in `folder`. Returns the number of new rides."""
    results_log = ResultsLog(rides_dir / "results.json")
    known = {r.fit_file for r in results_log.load()} | {p.name for p in rides_dir.glob("*.fit")}
    new = already = 0
    skipped: list[tuple[Path, str]] = []
    for item in scan(folder):
        if not isinstance(item, Ride):
            skipped.append(item)
            continue
        if item.fit_name in known:
            already += 1
            continue
        if write:
            if new == 0 and results_log.path.exists():
                shutil.copy2(results_log.path, results_log.path.with_name("results.before-zwift.json"))
            save(item, rides_dir, results_log)
        known.add(item.fit_name)
        new += 1
        s = summarize(NAME, item.started_at_unix, item.records, ftp_test=False)
        when = time.strftime("%a %d %b %Y %H:%M", time.localtime(item.started_at_unix))
        hr = f"{s.avg_hr_bpm} bpm" if s.avg_hr_bpm else "no HR"
        print(
            f"  {when}  {s.duration_s // 60:3d} min  {s.distance_m / 1000:5.1f} km  {s.avg_power_w:3d} W  {hr}",
            flush=True,
        )
    for path, why in skipped:
        print(f"  skipped {path.name}: {why}")
    print(f"\n{new} {'imported' if write else 'to import'}, {already} already there, {len(skipped)} skipped.")
    print(f"Rides folder: {rides_dir}")
    if new and not write:
        print("Nothing was changed. Close the app, then run again with --write to import.")
    return new


def main() -> None:
    parser = argparse.ArgumentParser(description="Import past Zwift rides (preview unless --write).")
    parser.add_argument("folder", nargs="?", type=Path, default=ZWIFT_DIR, help=f"default: {ZWIFT_DIR}")
    parser.add_argument("--write", action="store_true", help="actually import the rides")
    args = parser.parse_args()
    if not args.folder.is_dir():
        sys.exit(f"No such folder: {args.folder}")
    rides_dir = settings.get_rides_dir()
    if not rides_dir.is_dir():
        sys.exit(f"Rides folder not found: {rides_dir}. Open the app once first.")
    logging.disable(logging.WARNING)  # fit_tool is chatty about fields it doesn't know
    run(args.folder, rides_dir, args.write)


if __name__ == "__main__":
    main()
