"""Numbers from past rides, for answering training questions.

Run from the project root:
    uv run python .opencode/skills/coach/scripts/rides.py list [count]   # newest first, default 15
    uv run python .opencode/skills/coach/scripts/rides.py show [ride]    # default: the latest ride
    uv run python .opencode/skills/coach/scripts/rides.py trend [weeks]  # by week, default 12

[ride] is a number from `list`, a date (2026-12-09) or part of the file name.
"~" marks numbers based on today's FTP because the ride didn't save its own.

Read-only: never modifies settings, rides or results.json.
"""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "src"))

from trainer import settings  # noqa: E402
from trainer.recording.recorder import Record  # noqa: E402
from trainer.recording.results import (  # noqa: E402
    ResultsLog,
    RideResult,
    _records_from_fit,
    best_rolling_power_w,
    ftp_from_fit,
)
from trainer.ui.summary_view import SummaryStats, apply_plan_targets, compute_stats  # noqa: E402
from trainer.ui.theme import ZONE_NAMES, zone_index_for_watts  # noqa: E402
from trainer.workout.library import WorkoutLibrary, _slug  # noqa: E402

DRIFT_MIN_S = 600  # shorter laps are mostly heart rate still catching up
DRIFT_SETTLE_S = 120


@dataclass
class Ride:
    result: RideResult
    records: list[Record]
    stats: SummaryStats
    ftp_guessed: bool

    @property
    def when(self) -> datetime:
        return datetime.fromtimestamp(self.result.started_at_unix)


def find_results(rides_dir: Path) -> list[RideResult]:
    """Rides whose FIT file is still there, newest first."""
    results = ResultsLog(rides_dir / "results.json").load()
    kept = [r for r in results if r.fit_file and (rides_dir / r.fit_file).exists()]
    if len(kept) < len(results):
        print(f"Note: {len(results) - len(kept)} ride(s) left out, FIT file missing.")
    return sorted(kept, key=lambda r: r.started_at_unix, reverse=True)


def load(result: RideResult, rides_dir: Path) -> Ride:
    path = rides_dir / result.fit_file
    records, _ = _records_from_fit(path)
    saved_ftp = result.ftp_w or ftp_from_fit(path)
    stats = compute_stats(
        result.workout_name, result.started_at_unix, records, saved_ftp or settings.get_ftp()
    )
    return Ride(result, records, stats, ftp_guessed=not saved_ftp)


def load_all(results: list[RideResult], rides_dir: Path) -> list[Ride]:
    rides = []
    for r in results:
        try:
            rides.append(load(r, rides_dir))
        except Exception as exc:
            print(f"Note: couldn't read {r.fit_file} ({exc})")
    return rides


def pick(results: list[RideResult], query: str) -> list[tuple[int, RideResult]]:
    if query.isdigit() and len(query) < 4:
        i = int(query)
        return [(i, results[i - 1])] if 1 <= i <= len(results) else []
    compact = query.replace("-", "") if query.replace("-", "").isdigit() else query
    return [(i, r) for i, r in enumerate(results, 1) if compact.lower() in r.fit_file.lower()]


def fmt(secs: float) -> str:
    m, s = divmod(round(secs), 60)
    return f"{m // 60}:{m % 60:02d}:{s:02d}" if m >= 60 else f"{m}:{s:02d}"


def val(x: float | None, spec: str = "", guessed: bool = False) -> str:
    return "-" if x is None else f"{'~' if guessed else ''}{x:{spec}}"


def mean(values: list[int | None]) -> float | None:
    known = [v for v in values if v is not None]
    return sum(known) / len(known) if known else None


def laps(records: list[Record]) -> list[list[Record]]:
    runs: list[list[Record]] = []
    for r in records:
        if runs and runs[-1][-1].step_idx == r.step_idx:
            runs[-1].append(r)
        else:
            runs.append([r])
    return [run for run in runs if len(run) > 2]  # our FIT files end in a stray one-second lap


def hr_drift_pct(lap: list[Record]) -> float | None:
    """How much watts per heartbeat fell from the first to the second half of a long, steady lap."""
    if len(lap) < DRIFT_MIN_S:
        return None
    lap = [r for r in lap[DRIFT_SETTLE_S:] if r.hr_bpm and r.power_w is not None]
    if len(lap) < DRIFT_MIN_S - DRIFT_SETTLE_S:
        return None
    half = len(lap) // 2
    w1, w2 = mean([r.power_w for r in lap[:half]]), mean([r.power_w for r in lap[half:]])
    if not w1 or abs(w2 - w1) / w1 > 0.05:
        return None  # a ramp or changed target: the halves aren't comparable
    first, second = (
        sum(r.power_w for r in part) / sum(r.hr_bpm for r in part) for part in (lap[:half], lap[half:])
    )
    return (first - second) / first * 100


def cmd_list(results: list[RideResult], rides_dir: Path, count: int) -> None:
    print(f"{len(results)} rides, newest first. FTP today: {settings.get_ftp()} W")
    print(
        f"{'#':>3}  {'date':<16} {'time':>7} {'avg W':>5} {'NP':>4} {'IF':>5} {'TSS':>5} {'HR':>4} {'rpm':>4}  name"
    )
    for i, ride in enumerate(load_all(results[:count], rides_dir), 1):
        s, g = ride.stats, ride.ftp_guessed
        print(
            f"{i:>3}  {ride.when:%Y-%m-%d %H:%M} {fmt(s.duration_s):>7} {val(s.avg_power_w):>5} "
            f"{val(s.normalized_power_w):>4} {val(s.intensity_factor, '.2f', g):>5} {val(s.tss, '.0f', g):>5} "
            f"{val(s.avg_hr_bpm):>4} {val(s.avg_cadence_rpm):>4}  {s.workout_name}"
        )


def cmd_show(ride: Ride) -> None:
    s, g, recs = ride.stats, ride.ftp_guessed, ride.records
    print(f"{s.workout_name}  ·  {ride.when:%a %Y-%m-%d %H:%M}  ·  {ride.result.fit_file}")
    print(f"FTP used: {val(s.ftp_w, '', g)} W" + (" (not saved with the ride, today's setting)" if g else ""))
    print(
        f"Time {fmt(s.duration_s)}  ·  avg {val(s.avg_power_w)} W  ·  NP {val(s.normalized_power_w)} W  ·  "
        f"IF {val(s.intensity_factor, '.2f', g)}  ·  TSS {val(s.tss, '.0f', g)}  ·  {val(s.work_kj)} kJ"
    )
    with_hr = sum(r.hr_bpm is not None for r in recs)
    hr = f"avg {s.avg_hr_bpm}, max {s.max_hr_bpm} bpm" if with_hr else "not recorded"
    if 0 < with_hr < 0.95 * len(recs):
        hr += f" (only {with_hr * 100 // len(recs)}% of the ride)"
    print(f"Heart rate {hr}  ·  cadence {val(s.avg_cadence_rpm)} rpm")
    bests = [f"{m} min {val(best_rolling_power_w(recs, m * 60))} W" for m in (1, 5, 20)]
    print("Best power: " + "  ·  ".join(bests))

    zones = [0] * len(ZONE_NAMES)
    for r in recs:
        z = zone_index_for_watts(r.power_w, s.ftp_w)
        if z is not None:
            zones[z] += 1
    total = sum(zones) or 1
    print(
        f"Time in power zones{' (~)' if g else ''}: "
        + ", ".join(
            f"Z{i} {n} {fmt(t)} ({t * 100 / total:.0f}%)"
            for i, (n, t) in enumerate(zip(ZONE_NAMES, zones), 1)
            if t
        )
    )

    if not g:
        slug = _slug(s.workout_name)
        plan = next(
            (w for w in WorkoutLibrary(settings.get_workouts_dir()).list() if _slug(w.name) == slug), None
        )
        apply_plan_targets(recs, plan, s.ftp_w, ride.result.plan_end_s)
    print("\nLaps (plan = the saved workout's target today, without +/- changes made while riding)")
    print(
        f"{'#':>3} {'start':>7} {'time':>6} {'plan':>5} {'avg W':>5} {'rpm':>4} {'HR':>4} {'max':>4}  drift"
    )
    for i, lap in enumerate(laps(recs), 1):
        beats = [r.hr_bpm for r in lap if r.hr_bpm]
        print(
            f"{i:>3} {fmt(lap[0].t_s):>7} {fmt(len(lap)):>6} {val(mean([r.target_w for r in lap]), '.0f'):>5} "
            f"{val(mean([r.power_w for r in lap]), '.0f'):>5} {val(mean([r.cadence_rpm or None for r in lap]), '.0f'):>4} "
            f"{val(mean(beats), '.0f'):>4} {val(max(beats, default=None)):>4}  {val(hr_drift_pct(lap), '+.1f')}"
            + ("%" if hr_drift_pct(lap) is not None else "")
        )
    print(
        "drift: drop in watts per heartbeat, first to second half of steady laps of 10+ min (first 2 min ignored)"
    )


def cmd_trend(results: list[RideResult], rides_dir: Path, weeks: int, today: date) -> None:
    this_week = today - timedelta(days=today.weekday())
    first = this_week - timedelta(weeks=weeks - 1)
    recent = [r for r in results if date.fromtimestamp(r.started_at_unix) >= first]
    by_week: dict[date, list[Ride]] = {first + timedelta(weeks=i): [] for i in range(weeks)}
    for ride in load_all(recent, rides_dir):
        day = ride.when.date()
        by_week.setdefault(day - timedelta(days=day.weekday()), []).append(ride)
    print(f"{len(recent)} of {len(results)} rides are in these {weeks} weeks (this week isn't over).")
    print(
        f"{'week of':<10} {'rides':>5} {'hours':>5} {'kJ':>5} {'TSS':>5}  best W: {'1 min':>5} {'5 min':>5} {'20 min':>6}"
    )
    for week, rides in sorted(by_week.items()):
        if not rides:
            print(f"{week}     0")
            continue
        bests = [
            max((b for r in rides if (b := best_rolling_power_w(r.records, m * 60))), default=None)
            for m in (1, 5, 20)
        ]
        print(
            f"{week} {len(rides):>5} {sum(r.stats.duration_s for r in rides) / 3600:>5.1f} "
            f"{sum(r.stats.work_kj or 0 for r in rides):>5} "
            f"{val(sum(r.stats.tss or 0 for r in rides), '.0f', any(r.ftp_guessed for r in rides)):>5}  "
            f"        {val(bests[0]):>5} {val(bests[1]):>5} {val(bests[2]):>6}"
        )


def main(argv: list[str]) -> int:
    cmd, arg = (argv[1] if len(argv) > 1 else ""), (argv[2] if len(argv) > 2 else None)
    bad_count = cmd in ("list", "trend") and arg is not None and not (arg.isdigit() and int(arg) > 0)
    if cmd not in ("list", "show", "trend") or len(argv) > 3 or bad_count:
        print(__doc__)
        return 2
    logging.disable(logging.WARNING)  # fit_tool is chatty about fields it doesn't know
    rides_dir = settings.get_rides_dir()
    results = find_results(rides_dir)
    if not results:
        print(f"No rides in {rides_dir}")
        return 1
    if cmd == "list":
        cmd_list(results, rides_dir, int(arg or 15))
    elif cmd == "trend":
        cmd_trend(results, rides_dir, int(arg or 12), date.today())
    else:
        matches = pick(results, arg or "1")
        if len(matches) != 1:
            print(f"{len(matches)} rides match '{arg}'" + (", pick one by number:" if matches else ""))
            for i, r in matches:
                print(f"{i:>3}  {r.fit_file}")
            return 1
        cmd_show(load(matches[0][1], rides_dir))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
