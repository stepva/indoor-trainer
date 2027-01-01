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

## Run from source

Needs [uv](https://docs.astral.sh/uv/) and Git.

```bash
git clone https://github.com/stepva/indoor-trainer.git
cd indoor-trainer
uv run trainer   # installs dependencies on first run
```

On first launch macOS will ask for **Bluetooth** permission for the Python
process — allow it (System Settings → Privacy & Security → Bluetooth).

## Developing

```bash
uv run trainer-dev
```

Restarts the app whenever you save a `.py` file under `src/`. **Cmd+R** in the app restarts it on
demand, and closing the window stops the launcher. The trainer and HR sensor need reconnecting after each restart, so avoid
editing mid-ride.

## Build and release

`uv run trainer-build` builds the standalone app into `dist/` for the system it runs on:

| Built on | File to share |
|---|---|
| Mac | `Indoor-Trainer-<version>.dmg` |
| Windows | `Indoor-Trainer-<version>-windows.zip` |

A Mac build only runs on the kind of processor it was built on, so build on Apple Silicon.

To publish a version:

1. Set `__version__` in `src/trainer/__init__.py` (it names the files and shows in Settings) and push to `main`.
2. On GitHub's Actions tab, download `Indoor-Trainer-mac` from the latest **Mac build** run and
   `Indoor-Trainer-windows` from the latest **Windows build** run. GitHub wraps each in an extra zip; the file to
   share is the one inside. Or run `uv run trainer-build` on each system.
3. Try both files, ideally on computers that have never had the app, including connecting a trainer.
4. Create a GitHub release with a new tag (`v<version>`) and attach both files.

The apps aren't signed with paid Apple or Microsoft certificates, so people see a security warning the first time
they open them. The README's install steps cover that.
