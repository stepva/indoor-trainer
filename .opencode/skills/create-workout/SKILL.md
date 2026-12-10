---
name: Create Workout
description: Create a new indoor-trainer workout file (workouts/*.json) from a description like "4x8 min threshold" or "1 hour endurance", with targets as % of FTP
---

# Create a workout file

Workouts are JSON files in `workouts/`. Targets are **percent of FTP** (`88` = 88%); the app converts
to watts using the FTP at ride start. Personal workouts are gitignored on purpose: **never commit or `git add` a new workout** unless
the user explicitly asks.

## Workflow

1. If duration, intensity or structure is genuinely ambiguous, ask one short question. Otherwise
   pick sensible defaults (below) and say what you chose.
2. Use whole-number percentages. If the user gives watts, convert with the current FTP (read-only):
   `uv run python .opencode/skills/create-workout/scripts/check_workout.py --ftp`
3. Write `workouts/<slug>.json` (see format). If the file already exists, ask before overwriting.
4. Validate and summarise:
   `uv run python .opencode/skills/create-workout/scripts/check_workout.py workouts/<slug>.json`
   Fix any `ERROR`, and either fix or mention any `WARN`.
5. Reply with a short table (step, time, %FTP, watts at current FTP, zone). Tell the user to restart or
   re-open the library screen if the app is already running (it lists the folder on refresh).

## File format

```json
{
  "format": 2,
  "name": "4x8 Threshold",
  "steps": [
    {"kind": "ramp",   "duration_s": 600, "target_pct": null, "ramp_from_pct": 50,   "ramp_to_pct": 70,   "label": "Warmup"},
    {"kind": "steady", "duration_s": 480, "target_pct": 100,  "ramp_from_pct": null, "ramp_to_pct": null, "label": "Interval 1"}
  ]
}
```

- Top level: `format` (required, must be `2`; files without it are skipped as the old watts format),
  `name` (required), `steps` (required), `ftp_test` (omit unless it is an FTP test),
  `created_at` (optional unix time; omit it and the app uses the file's creation time).
- Step `kind`:
  - `steady`: holds `target_pct`.
  - `ramp`: linear `ramp_from_pct` -> `ramp_to_pct` over the step. Set `target_pct` to null.
  - `free`: no ERG target, still recorded.
- Always write all six step keys (`kind`, `duration_s`, `target_pct`, `ramp_from_pct`,
  `ramp_to_pct`, `label`), using `null` for the unused ones, to match the bundled files. Unknown keys on a step
  crash loading; unknown top-level keys are ignored.
- `duration_s` is an integer number of seconds. Indent with 2 spaces.
- File name is the slug of `name`: lowercase, non-alphanumerics collapsed to `-`
  (`4x8 Threshold` -> `4x8-threshold.json`). The checker warns if they differ.
- Repeats have no loop construct: write each interval and recovery out as separate steps and label
  them ("Interval 3/4", "Recovery 3/4").

## Zones (% of FTP, Coggan; matches the app's colours)

| Zone | % FTP | Use |
|---|---|---|
| Z1 | < 55 | Recovery, warm-up start, cool-down |
| Z2 | 55-75 | Endurance |
| Z3 | 76-90 | Tempo |
| Sweet spot | 88-94 | Spans Z3/Z4 |
| Z4 | 91-105 | Threshold |
| Z5 | 106-120 | VO2 max |
| Z6 | 121-150 | Anaerobic |
| Z7 | > 150 | Neuromuscular (short efforts only) |

## Defaults when unspecified

- Warm-up: 5-10 min ramp from ~50% to ~70% FTP (label "Warmup").
- Recoveries between intervals: ~50-55% FTP, about half the interval length (labelled "Recovery").
- Cool-down: 5 min steady at ~50% FTP, as the **last** step (labelled "Cooldown").
- Endurance-only rides need no recovery steps.
- Name: short and descriptive, e.g. "4x8 Threshold", "60 min Zone 2". Include the duration for
  steady sessions.

## Constraints

- The ride screen floors every ERG target at 30 W, so avoid very low percentages (under ~25%).
- The last step should be easy: the "-> Cooldown" button jumps straight to it, and Skip step on the
  last step finishes the ride.
- Efforts under ~15 s respond poorly in ERG (the trainer lags). Prefer 20 s+ or mention the caveat.
- Set `"ftp_test": true` only for real FTP tests (finishing offers to update FTP from 0.75 x best
  1-minute power, so they need a hard ramp or a 1-minute-capable structure).
- The rider can nudge all targets +-5 W live (bias), so don't build slack into the numbers.
