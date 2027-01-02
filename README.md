# Cranker

A small local app for macOS and Windows that connects to a smart indoor trainer, such as a **Decathlon Van Rysel
D500** or a **Wahoo KICKR**, over Bluetooth (FTMS), drives it in **ERG mode** through a ready-made
workout or one you build yourself, optionally records HR from a **Garmin watch** broadcasting over
BLE, and exports a **.fit** file you can drag into Garmin Connect / Strava.

No accounts, no cloud — your rides stay on your computer. The app only goes online to ask GitHub once a day
whether there's a newer version, which you can turn off in Settings.

[![Riding an over-unders workout](docs/screenshots/ride.png)](docs/screenshots/ride.png)

| Workouts | Ride summary | Past rides |
|---|---|---|
| [![Workout library](docs/screenshots/library.png)](docs/screenshots/library.png) | [![Ride summary](docs/screenshots/summary.png)](docs/screenshots/summary.png) | [![Past rides](docs/screenshots/past-rides.png)](docs/screenshots/past-rides.png) |

## Install

### Quick install

Paste one line into a terminal. It downloads the latest version from this page's
[Releases](https://github.com/stepva/indoor-trainer/releases), checks it and installs it. Run it again to repair or
update.

**Mac** (Apple Silicon, M1 or later), in **Terminal**:

```bash
curl -fsSL https://raw.githubusercontent.com/stepva/indoor-trainer/main/install.sh | bash
```

**Windows**, in **PowerShell**:

```powershell
irm https://raw.githubusercontent.com/stepva/indoor-trainer/main/install.ps1 | iex
```

The app isn't signed by Apple or Microsoft. Installed this way you normally won't see their warning about that, so
only do it if you trust this project. You can read the scripts first: [install.sh](install.sh),
[install.ps1](install.ps1).

Allow **Bluetooth** if asked, and don't pair the trainer in your computer's own settings; the app finds it itself.

### If you have Indoor Trainer

That's the old name of this app. It can't update itself to Cranker, so run the quick install above once: it replaces the
old app and keeps your rides, workouts and settings. If you install by hand instead, delete the old app yourself.

### Install by hand

Download the latest version from the [Releases page](https://github.com/stepva/indoor-trainer/releases).
No Python needed. To run the code directly instead, see [Run from source](docs/advanced.md#run-from-source).

#### Mac

Needs a Mac with Apple Silicon (M1 or later).

1. Open `Cranker-<version>.dmg` and drag **Cranker** onto **Applications**.
2. Open it from Applications. If macOS blocks it, go to **System Settings → Privacy & Security** and click
   **Open Anyway**: the app isn't notarized by Apple. This is only needed the first time.
3. Allow **Bluetooth** when asked. You can change this later in **System Settings → Privacy & Security → Bluetooth**.

#### Windows

1. Right-click `Cranker-<version>-windows.zip` → **Extract All…**. Don't run it from inside the zip.
2. Open the extracted folder and double-click **Cranker.exe**. Keep the files next to it together.
3. If Windows says "Windows protected your PC", click **More info → Run anyway**: the app isn't signed.
4. Turn Bluetooth on. Don't pair the trainer in Windows settings; the app finds it itself.

### Updates

The app looks for a newer version once a day when it starts, or when you click **Check now** in Settings. If there is
one, **Update available** appears at the top right. Click it, then **Update**, then **Restart to update** when it's
ready. Your rides, workouts and settings are kept, and if the new version doesn't start, the old one comes back. On a Mac, keep the app in **Applications**, and click **Allow** if it asks for Bluetooth again afterwards.

## Workflow

1. **Workouts tab**: pick a workout or click **+ New workout** to build one. **Workout templates** (bottom right) adds ready-made workouts (from `workout-examples/`) to your library.
2. Click **Start ▶** to open the ride view.
3. Click **Connect trainer** and pick yours. (Make sure no other app — Zwift, MyHomeTrainer — is connected to it.)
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

## Files

By default everything lives in `~/Documents/Cranker/` (both folders can be changed in Settings;
if you used the app when it was called Indoor Trainer, it's still `~/Documents/Indoor Trainer/`):

- `Workouts/*.json` — your workout library
- `Rides/*.fit`     — exported activities (upload these)
- `Rides/*.png`     — share images for Strava (one per ride)

## Notes

- Speed and distance are calculated from your power, as if riding a flat road. The
  trainer's own speed isn't used because it only follows cadence, not effort. You can
  set weight, aerodynamic drag and rolling resistance in **Settings → Advanced**.
  Watts and HR are the real measurements.
- Used with the Van Rysel D500 and the Wahoo KICKR. Other smart trainers that support FTMS
  with ERG control should work too, but they're untested.
- ERG only by design.

## More

[Advanced guide](docs/advanced.md): importing old Zwift rides, the workout file format, running from source,
and building releases.
