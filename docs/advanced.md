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
| Mac | `Cranker-<version>.dmg` |
| Windows | `Cranker-<version>-windows.zip` |

A Mac build only runs on the kind of processor it was built on, so build on Apple Silicon.

Versions are dates, such as `2027.1.1` (a second one that day is `2027.1.1.2`). They are filled in when a release
is built, so there is nothing to edit. Anything else calls itself a development version.

To publish one:

1. Push to `main`. On GitHub's Actions tab, open **Release** and click **Run workflow**.
2. It builds and checks both apps, then adds a **draft** to the Releases page with the files and a list of the
   commits since the last release. Tidy that list up: it's what people read before updating.
3. Download both files from the draft and try them, ideally on computers that have never had the app, including
   connecting a trainer.
4. Click **Publish release**. Installed copies show an update notice within a day. Leave **Set as a pre-release**
   off, or they won't.

If something is wrong, delete the draft, fix it and run **Release** again.

Keep the file names and the app's name as they are: installed copies find their update by them (`.dmg`, `-windows.zip`) and compare it
with the checksum GitHub shows for the file. Both builds also let the packaged app update itself to a newer build
(`scripts/test_update.py`), and no draft is made if that fails.

The apps aren't signed with paid Apple or Microsoft certificates, so people see a security warning the first time
they open them. The README's install steps cover that. Updates the app
installs itself don't show it.
