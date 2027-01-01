# Advanced guide

Extras beyond the everyday use covered in the [README](../README.md).

## Importing old Zwift rides

If Zwift was used on this computer, its rides can be added to **Past rides**:

```bash
uv run python scripts/import_zwift.py            # preview, changes nothing
uv run python scripts/import_zwift.py --write    # import (close the app first)
```

## Workout format

Each workout is a JSON file in your workouts folder. Targets are **percent of FTP** (`88` = 88%),
converted to watts using your FTP setting when the ride starts. Step kinds:

- `steady` — hold `target_pct` for `duration_s` seconds
- `ramp`   — linearly interpolate from `ramp_from_pct` → `ramp_to_pct`
- `free`   — no ERG target (still records data)

```json
{
  "format": 2,
  "name": "Sweet Spot Express",
  "description": "One 20 minute block at 90% in half an hour.",
  "steps": [
    {"kind": "ramp",   "duration_s": 300,  "target_pct": null, "ramp_from_pct": 45,   "ramp_to_pct": 65,   "label": "Warmup"},
    {"kind": "steady", "duration_s": 1200, "target_pct": 90,   "ramp_from_pct": null, "ramp_to_pct": null, "label": "Sweet Spot"},
    {"kind": "steady", "duration_s": 300,  "target_pct": 45,   "ramp_from_pct": null, "ramp_to_pct": null, "label": "Cooldown"}
  ]
}
```

You can edit the JSON files directly or use the in-app builder. `description` is optional and shown in the
template picker and under each workout in the library.

## Older checkouts

Checkouts that already had rides or workouts in the project's `rides/` and `workouts/` folders keep
using them (pinned once on first launch); use **Reset** in Settings to switch to the Documents folders.

## Developing

```bash
uv run trainer-dev
```

Restarts the app whenever you save a `.py` file under `src/`. **Cmd+R** in the app restarts it on
demand, and closing the window stops the launcher. The trainer and HR sensor need reconnecting after each restart, so avoid
editing mid-ride.
