# Indoor Trainer

A small local macOS app that connects to a **Decathlon Van Rysel D500** indoor
trainer over Bluetooth (FTMS), drives it in **ERG mode** through a ready-made
workout or one you build yourself, optionally records HR from a **Garmin watch** broadcasting over
BLE, and exports a **.fit** file you can drag into Garmin Connect / Strava.

No accounts, no cloud — everything is on your Macbook.

[![Riding an over-unders workout](docs/screenshots/ride.png)](docs/screenshots/ride.png)

| Workouts | Ride summary | Past rides |
|---|---|---|
| [![Workout library](docs/screenshots/library.png)](docs/screenshots/library.png) | [![Ride summary](docs/screenshots/summary.png)](docs/screenshots/summary.png) | [![Past rides](docs/screenshots/past-rides.png)](docs/screenshots/past-rides.png) |

## Run

```bash
cd indoor-trainer
uv run trainer   # installs dependencies on first run
```

On first launch macOS will ask for **Bluetooth** permission for the Python
process — allow it (System Settings → Privacy & Security → Bluetooth).

### Windows

No Python needed: get `Indoor-Trainer-<version>-windows.zip` (built by the **Windows build** GitHub
Action, or by `uv run trainer-build` on a Windows PC), then:

1. Right-click the zip → **Extract All…**. Don't run it from inside the zip.
2. Open the extracted folder and double-click **Indoor Trainer.exe**. Keep the files next to it together.
3. If Windows says "Windows protected your PC", click **More info → Run anyway**: the app isn't signed.
4. Turn Bluetooth on. Don't pair the trainer in Windows settings; the app finds it itself.

### Developing

```bash
uv run trainer-dev
```

Restarts the app whenever you save a `.py` file under `src/`. **Cmd+R** in the app restarts it on
demand, and closing the window stops the launcher. The trainer and HR sensor need reconnecting after each restart, so avoid
editing mid-ride.

## Workflow

1. **Library tab**: pick a workout or click **+ New workout** to build one. **Workout templates** (bottom right) adds ready-made workouts (from `workout-examples/`) to your library.
2. Click **Start ▶** to open the ride view.
3. Click **Connect trainer** and pick your D500. (Make sure no other app — Zwift, MyHomeTrainer — is connected to it.)
4. Click **Connect HR** and pick your Garmin. On the watch:
   *Settings → Sensors & Accessories → Wrist Heart Rate → Broadcast Heart Rate → Broadcast Now*. A chest strap also works.
5. Click **Start ▶** in the ride view. The trainer will follow each step's target wattage.
   Not done when the workout is? Turn on **Keep riding** (or press **K**) any time before it ends: the ride
   carries on at the cooldown's watts, **+/−** changes them, and **→ Cooldown** or **Finish** wraps it up.
6. **Pause / Skip step / Finish** as needed. **Finish** writes a FIT file to your rides folder
   and opens a **summary page** with your stats and the workout profile. A matching
   share image (`<ride>.png`, 1600x1000) is saved automatically — add it as the
   photo when you upload the ride to Strava. You can reopen (and regenerate) the
   summary for any past ride from **Past rides → Summary**.
7. Drag the `.fit` into Garmin Connect (Activities → Upload) or Strava (Upload → File).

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

## Files

By default everything lives in `~/Documents/Indoor Trainer/` (both folders can be changed in Settings):

- `Workouts/*.json` — your workout library
- `Rides/*.fit`     — exported activities (upload these)
- `Rides/*.png`     — share images for Strava (one per ride)

Checkouts that already had rides or workouts in the project's `rides/` and `workouts/` folders keep
using them (pinned once on first launch); use **Reset** in Settings to switch to the Documents folders.

## Notes

- Speed and distance are calculated from your power, as if riding a flat road. The
  trainer's own speed isn't used because it only follows cadence, not effort. You can
  set weight, aerodynamic drag and rolling resistance in **Settings → Advanced**.
  Watts and HR are the real measurements.
- Built for and used with the Van Rysel D500. Other smart trainers that support FTMS
  with ERG control (such as recent Wahoo KICKRs) should work, but they're untested.
- ERG only by design.
