# AGENTS.md

Cranker (`trainer.APP_NAME`; called Indoor Trainer until January 2027): local macOS desktop app (PySide6 + asyncio via qasync) that drives an FTMS smart trainer (used with a
Van Rysel D500 and a Wahoo KICKR) in **ERG mode** over BLE, records heart rate from any BLE HR source (e.g. a Garmin in broadcast mode),
and exports `.fit` activities plus a shareable summary image. Single user; no accounts, no cloud.
`README.md` has installation and the end-user workflow; `docs/advanced.md` has the Zwift import, workout file format,
running from source, dev mode and the release steps.

## Run / develop

- `uv run trainer` (entry point `trainer.app:main`; `uv run` syncs dependencies, including the `dev` group, first). Python >=3.11.
- `uv run trainer-dev` (`trainer.dev`, needs the `dev` group's `watchfiles`) restarts the app on saved `.py`
  changes under `src/`; Cmd+R restarts on demand (exit code 75, enabled by the `TRAINER_DEV` env var in
  `MainWindow._setup_dev_mode`). Normal runs are unaffected.
- `uv run trainer-build` (`trainer.build`, PyInstaller from the `dev` group) builds the standalone app from
  `packaging/indoor-trainer.spec` into `dist/` (`.app` with the Bluetooth `Info.plist` key on macOS, plus a
  drag-to-Applications `Cranker-<version>.dmg` made with `hdiutil`; a folder plus
  `Cranker-<version>-windows.zip` on Windows). Build on each target OS.
- `.github/workflows/windows-build.yml` (pushes to `main` and `build/**`) and `mac-build.yml` (only `build/**`, as Mac
  runners are scarce) also run by hand and for releases. They build the Windows zip and the Apple Silicon dmg and run the packaged app with `--self-check` (`trainer.selfcheck`),
  which has no real Bluetooth.
- Deps: bleak (BLE), PySide6 (UI), pyqtgraph, qasync (Qt + asyncio loop), fit-tool (FIT encode/decode).
- Versions are dates (`2027.1.1`). `__version__` in `src/trainer/__init__.py` stays `0.0.0.dev0` in git;
  `.github/workflows/release.yml` (run by hand, `main` only) picks the date, calls the two build workflows with it
  and creates a draft release. A temporary `release/<version>` branch holds the commit meanwhile, as GitHub refuses the
  draft if `main`'s workflow files change during the builds. `pyproject.toml` (via hatch), the spec, file names and Settings all read `__version__`.
- Tests: `uv run pytest` (`tests/`, pure logic and file round-trips; no real BLE; `test_ble.py` runs the BLE clients against a fake `BleakClient`, `test_ride_view.py` drives the ride screen with fake sensors). `conftest.py`
  gives each test its own settings file via `TRAINER_SETTINGS_DIR`; `tests/helpers.py` has `make_records`. Lint with `uv run ruff check .` and
  `uv run ruff format .` (config in `pyproject.toml`). For UI changes also run a headless smoke test, constructing what you touched:
  `QT_QPA_PLATFORM=offscreen uv run python -c "..."`. Offscreen runs automatically get a throwaway settings
  file (`settings._store`), so they can't change the user's real settings.
- **Never touch the user's real settings from tests or scripts.** On macOS they live in a native plist
  (`~/Library/Preferences/com.indoor-trainer.indoor-trainer.plist`) that `QSettings.setPath` /
  `setDefaultFormat` do *not* redirect; the old conftest relied on that and wiped the saved trainer, HR
  sensor, FTP and physics on every `pytest` run. Always go through `settings._store()`, and set
  `TRAINER_SETTINGS_DIR=<dir>` to point it at `<dir>/indoor-trainer.ini`.
- README screenshots (`docs/screenshots/`) come from `uv run python scripts/screenshots.py`: the real window on
  temporary folders and settings with a simulated ride. Rerun it on macOS after visible UI changes.
- `scripts/import_zwift.py` converts Zwift's local FIT files into ours (preview unless `--write`). Zwift's quirks
  (junk after text fields, pauses, HR 0) are handled there on purpose, not in the app.
- `.opencode/skills/coach/` answers questions about past rides. Its read-only `scripts/rides.py` reuses `compute_stats`,
  `apply_plan_targets` and `_records_from_fit`, so check it when changing those (`tests/test_coach_rides.py`).
- CI (`.github/workflows/ci.yml`, pushes to `main` and PRs) runs the ruff checks on Linux and pytest on Windows
  and Linux with Python 3.11. macOS runners are slow, so run pytest locally on a Mac before pushing.
- BLE hardware and a live ride can't be exercised headless. Don't claim those paths were tested.
- Logs go to the terminal and a rotating `trainer.log` in the per-user log folder (`settings.log_dir()`:
  `~/Library/Logs/Cranker/` on macOS, `%LOCALAPPDATA%\Cranker\Logs` on Windows), revealable
  from Settings > Storage. Uncaught exceptions are logged.
- First launch needs macOS Bluetooth permission for the Python process.

## Architecture overview

```
 BLE (bleak)                     Qt UI (PySide6)                       Disk
 ┌──────────┐  samples   ┌─────────────────────────┐  FIT/PNG/JSON  ┌─────────────┐
 │ FtmsClient├──────────►│ RideView                │───────────────►│ rides dir    │
 │ HrmClient │◄──────────┤  ├ WorkoutRunner (1 Hz) │                │ workouts/    │
 └──────────┘ ERG target │  ├ Recorder (1 Hz)      │                │ QSettings    │
                         │  └ autosave             │                └─────────────┘
                         └─────────────────────────┘
```

Everything runs on one thread: qasync merges the Qt and asyncio event loops. BLE work is coroutines
(`asyncio.ensure_future`); BLE callbacks run off the Qt path and reach the UI through Qt `Signal`s
(`RideView._bike_sample`, `_hr_value`, `_trainer_dropped`, ...). `WorkoutRunner.tick()` is deliberately
synchronous; it fires the trainer write fire-and-forget so the caller can see step changes immediately.

### Modules (`src/trainer/`)

| Path | Role |
|---|---|
| `app.py` | Entry point: legacy folder migration, logging, `QApplication`, Fusion style + QSS theme, qasync loop, opens `MainWindow` |
| `icon.py` | Code-drawn app icon: window icon, plus `.icns`/`.ico` written by `trainer-build` into `build/icon/` for the spec |
| `settings.py` | `QSettings` getters/setters with defaults (rides/workouts folders, FTP) |
| `updates.py` | `UpdateChecker`: daily look at GitHub's latest release (started only by `app.main`, never for development versions), remembered in settings. `Updater`: downloads it and compares GitHub's checksum. Uses QtNetwork because a packaged Python can't find CA certificates |
| `updater.py` | Qt-free: unpacks an update, checks it starts, swaps it in and rolls back (see "Self-update") |
| `keep_awake.py` | Prevents system/display sleep during a ride (`caffeinate -w <pid>` on macOS, `SetThreadExecutionState` on Windows) |
| `physics.py` | Watts -> flat-road speed by solving `P = ½ρCdA·v³ + Crr·m·g·v` (Newton); mass/CdA/Crr default to constants and are user-tunable in Settings > Advanced (snapshotted onto `Recorder.physics` at ride start) |
| `ble/ftms.py` | `FtmsClient`: scan, connect, parse Indoor Bike Data (speed/cadence/power), request control, set target power, reconnect-aware drop callback. Subscribes to control point answers before the first command (FTMS requires it); a refusal raises `TrainerRefused`, a trainer that never answers is written to without waiting |
| `ble/hrm.py` | `HrmClient`: standard HR service (0x180D) scan/connect/notify; same drop-callback pattern |
| `workout/model.py` | `Step` (`steady`/`ramp`/`free`, %FTP targets) and `Workout` dataclasses, versioned JSON round-trip |
| `workout/library.py` | `WorkoutLibrary`: one JSON per workout in `workouts/` (filename = slug of name); lists/imports bundled examples from `workout-examples/` |
| `workout/runner.py` | `WorkoutRunner` state machine (IDLE/RUNNING/PAUSED/FINISHED): step progression, skip, jump to last step, ride-wide watt bias, the "Keep riding" extra block |
| `workout/clock.py` | `TickClock`: how many wall-clock seconds are due, so delayed/throttled 1 Hz ticks are caught up instead of lost |
| `recording/recorder.py` | `Recorder`: latest sensor values -> one `Record` per second (power, cadence, HR, speed, distance, target, step index) |
| `recording/fit_writer.py` | FIT activity: file id, 1 Hz records, one lap per step, session, activity |
| `recording/autosave.py` | Crash safety: hidden `.autosave__*.json` each minute; recovered into FIT + results at next start |
| `recording/results.py` | `RideResult` + `ResultsLog` (`results.json` history), per-ride summaries, backfill/import from FIT files |
| `ui/main_window.py` | `QStackedWidget` host: builds all screens, owns navigation and cross-screen actions |
| `ui/nav_bar.py` | `NavBar`: the tabs (Workouts, Past rides, Settings) above the stack |
| `ui/library_view.py` | Workout list with profile thumbnails; Start/Edit/Duplicate/Delete |
| `ui/builder_view.py` | Workout editor: step table + live profile preview |
| `ui/ride_view.py` | The live ride screen (see below) |
| `ui/summary_view.py` | Post-ride summary: stats (NP, IF, TSS, work, ...), `SummaryCard` that also renders the share PNG |
| `ui/rides_view.py` | Past rides list from `results.json`, reveal in Finder/Explorer, open summary |
| `ui/settings_view.py` | Settings screen |
| `ui/widgets.py` | `MetricTile` (optional background `Trend` graph via `set_trend`)/`StepperTile`, `WorkoutBar` (profile + progress cursor; `hover_info=True` adds per-step hover tooltips, used on the ride screen), `build_profile_segments`, and the per-OS helpers `play_system_sound` and `reveal_file` |
| `ui/theme.py` | Palette, Coggan 7-zone colours, global stylesheet (QSS) |
| `ui/update_notice.py` | `UpdateNotice`: pill at the end of the tab bar (available, progress, Restart to update) and the panel it opens |

Screens are wired by plain callbacks passed to constructors (`on_back`, `on_start`, `on_summary`, ...), not
signals between screens. `MainWindow` is the only place that knows about more than one screen.
The tab bar is hidden on the ride, builder and summary screens, so a live ride can't be left by a stray click; those
have their own way out, and ride and summary return to the tab they were opened from (`_show_last_tab`).

## Workouts

- A workout is a named list of steps. `steady`: hold `target_pct`. `ramp`: interpolate `ramp_from_pct` ->
  `ramp_to_pct`. `free`: no ERG target, still records. `Step.watts_at(t, ftp)` is the single source of truth
  for targets.
- **Targets are percent of FTP** (`88` = 88%). `WorkoutRunner.ftp` converts them; `RideView` sets it to the
  ride's FTP snapshot at start. Bias, the 30 W floor and trainer clamping apply to the resulting watts.
- Files carry `"format": 2` (`model.FORMAT_VERSION`). `Workout.from_dict` raises on anything else and
  `WorkoutLibrary.list` skips such files with a logged warning; old absolute-watts files are not migrated.
- Storage: `<workouts folder>/<slug>.json` (default `~/Documents/Cranker/Workouts`, configurable in Settings;
  `MainWindow._change_workouts_dir` repoints the shared `WorkoutLibrary.root`). Renaming in the builder deletes the old file (`save(old_name=...)`).
  `Workout.from_dict` ignores unknown keys. `workouts/*.json` is gitignored (personal library).
- Examples: `workout-examples/*.json` (tracked) are never copied automatically. The library's "Workout
  templates" button (and the empty-library prompt) opens `ImportExamplesDialog`, listing examples whose
  slug file isn't already in the workouts folder (`WorkoutLibrary.available_examples`), all unchecked.
  The set (~30) aims to cover every zone with short and long options so casual users needn't build
  their own. Each example must be named `<slug>.json` and have a `description`
  (`test_bundled_example_files_are_consistent`).
- `Workout.description` (optional, only written when non-empty) is shown in the template picker and under
  each library row; edited in the builder.
- `Workout.ftp_test` flags FTP-test workouts (see FTP below); it is only written to JSON when true.
- `Workout.created_at` (unix time, optional) drives the library's "Created" sort. `WorkoutLibrary.save` fills
  it when missing from the file being replaced (stored value, else file birth time) or now; files without it
  fall back to their birth time via `WorkoutLibrary.created_at`. Duplicates get a fresh time.

## Ride lifecycle (`ui/ride_view.py`)

1. `load_workout` creates a fresh `WorkoutRunner` (bias resets to 0).
2. Connect trainer and (optionally) HR via scan + device picker. Start needs the trainer connected.
3. **Start** runs a 15 s countdown (cancellable via the Pause/Cancel button), then `recorder.start()`
   and `runner.start()`.
4. A 1 Hz `QTimer` calls `_tick`: runner tick (sends ERG target on change), `recorder.tick`, workout bar
   progress, autosave every `AUTOSAVE_INTERVAL_S`, UI tiles, step caption.
5. Finish happens automatically at workout end (unless Keep riding is on) or via the button (guarded by `_finish_done`, so it's
   idempotent): write FIT, append `RideResult`, delete the autosave, then emit `FinishedRide` to
   `MainWindow._show_ride_summary`, which shows the summary page and saves the share PNG. The page's
   "Discard ride" button (fresh rides only, via `FinishedRide.result`) reuses `rides_view.delete_ride`:
   confirm, trash FIT + PNG, remove from `results.json`.
6. BLE is torn down after finish so the next ride can reconnect.

Behaviours worth preserving:
- **Sensor staleness:** if no notification for `SENSOR_STALE_S` (5 s), the reading is cleared instead of
  being recorded as a flat line.
- **Drops & reconnects:** a trainer drop mid-ride clears bike data, cancels a countdown, and lets the user
  reconnect; on reconnect `runner.last_target_w = None` forces the ERG target to be re-sent. Drop callbacks
  fire only for unexpected disconnects, not our own `disconnect()`.
- **ERG bias:** Up/Down arrows or the Power tile's +/- shift every ERG target by 5 W, clamped to ±100 W
  (`BIAS_LIMIT_W`), with a 30 W floor on the resulting target.
- **Keyboard safety:** all buttons use `NoFocus` so Space can't "click" Back mid-workout; Space is
  pause/resume.
- "-> Cooldown" jumps to the final step (bail out of a ramp test); Skip step on the last step finishes.
- **Keep riding** (toggle or K, off for every new ride): one rule, "when the last block runs out, on = add
  10 more minutes, off = finish". `WorkoutRunner` appends a single extra step to its *own copy* of the workout
  (`runner.workout`; the saved one is never touched) and grows it by `KEEP_RIDING_CHUNK_S`, so it stays one
  block and one FIT lap. It starts at the watts being ridden (bias folded in, a ramp's end value), and +/- then
  sets its target directly instead of the bias. Skip step on the last step goes straight to it; "-> Cooldown"
  from it rides the planned last step again and ends. `runner.revision` tells `RideView._sync_plan` to redraw.
  - Finishing drops BLE and can't be undone, so with the toggle off the last `ENDING_NOTICE_S` (2 min) show
    "Ends in m:ss · K to keep riding".
  - In the extra block only, `IDLE_FINISH_S` (5 min) without power or cadence saves the ride and drops the idle
    tail; pausing prevents it.
- **Keep awake:** `keep_awake.acquire()` on Start (covers the countdown and pauses); released on countdown
  cancel, finish, and leaving the ride screen. On macOS it also opts out of App Nap, which froze the
  ride timer when the display turned off.
- **Wall-clock ticks:** `_tick` runs `TickClock.due()` ticks, catching up late/throttled timer fires;
  a stall over `MAX_CATCH_UP_S` (likely sleep) pauses the ride instead of inventing data.
- Trainer target is clamped to the trainer's supported power range read at connect time.
- **Tile trends:** Power, Cadence and HR tiles draw a faint 60 s graph (`ui/trend.Trend`, fed once per
  ride second in `RideView._push_trends`) behind the number, with a dashed target line: the biased ERG target
  for power, `settings.get_preferred_cadence()` for cadence, none for HR. Workouts will likely gain an
  optional per-step target cadence; when they do it must take priority over the preferred cadence here.

## Recording & data

- `Recorder` produces speed from `physics.virtual_speed_kph` (power-based, flat road) rather than the
  trainer's reported speed, which only tracks cadence with a single-ratio setup. Distance integrates that.
  Watts and HR are real measurements.
- `Record.step_idx` is the plan step index. FIT laps are one per contiguous step segment; when importing a
  FIT, `_records_from_fit` sets `step_idx` to the lap *ordinal* (skips make this differ from the plan), and
  `summary_view.apply_plan_targets` / `_match_laps_to_steps` reconcile it with a workout loosely by duration.
- `RideResult.plan_end_s` is the ride second where the plan ended and Keep riding time began (`None` = no extra).
  It keeps the extra laps out of that matching and out of `workout_history`. Past summaries therefore show no
  target bars for the extra part (FIT files don't carry targets); the just-finished summary does.
- Autosave: written atomically (tmp + replace) so a crash mid-write can't corrupt it. A clean finish deletes it.
- `results.json` is an index/cache; FIT files are the source of truth. `backfill_from_fit_dir` imports FIT
  files the log doesn't know, so deleting `results.json` is recoverable.
- When adding a `RideResult` field, give it a default: `ResultsLog.load` does `RideResult(**d)` on old files.
- `RideResult.power_trace` (~60 chunk-averaged watts, `results.power_trace`) feeds the Past rides sparkline;
  `None` = not computed yet, filled once from the FIT by `ResultsLog.fill_missing_traces` on refresh.
  Past rides has name search and a persisted sort (`rides_view.sort_rides`, `settings.get_rides_sort`). Rows open the summary on click; other actions live in a `QMenu` (styled via `theme.MENU_QSS`,
  set on the menu itself because the row's transparent stylesheet would cascade into the popup).
- Deleting a ride (Past rides) moves its FIT + PNG to the Trash (Recycle Bin on Windows) and removes it from `results.json`;
  the FIT must go too or `backfill_from_fit_dir` would re-import it.
- File naming: `YYYYMMDD-HHMMSS__<slug>.fit` with a matching `.png` share image.

## Summary / UI conventions

- `SummaryCard` is both the on-screen card and the PNG renderer (`render_image` at `EXPORT_SCALE`); keep them
  in sync by changing only the card.
- Stats: normalized power (30 s rolling, 4th-power mean), IF = NP/FTP, TSS from NP/IF/duration.
- Styling comes from `theme.py` constants and the global `QSS`; per-widget font sizes are set on the widget
  so the universal selector doesn't override tile sizes. Reuse the palette; don't hard-code colours.
- Zone colours use `theme.zone_color_for_watts(watts, ftp)` with Coggan thresholds.

## FTP

- FTP is a single global setting (`settings.get_ftp()` / `set_ftp()`, default 200 W), edited on the Settings
  screen. Workouts don't carry one. It drives ERG targets (workouts are %FTP) as well as zone colours and IF/TSS.
- Each ride snapshots the FTP at start (`RideView._ride_ftp`) and stores it in the FIT `threshold_power`,
  `RideResult.ftp_w`, and the autosave. Past summaries use `RideResult.ftp_w` -> FIT value
  (`results.ftp_from_fit`) -> current setting.
- Workouts marked `ftp_test` get an estimate of 0.75 × best 1-minute power; after the ride
  `MainWindow._offer_ftp_update` asks Update / Keep current and never changes FTP on its own. The old
  name regex (`results.is_ftp_test_name`) is only a fallback where the flag is unknown.

## Settings & rides folder

- `QSettings("indoor-trainer", "indoor-trainer")` via `settings._store()` (the only place that may construct
  it; it honours `TRAINER_SETTINGS_DIR` and the offscreen guard above). Add new settings as a getter/setter with a default in
  `settings.py` and expose them in `ui/settings_view.py`.
- The rides and workouts folders default to `~/Documents/Cranker/{Rides,Workouts}` (a packaged app's
  bundle is read-only and replaced on update) and can be changed on the Settings screen. People who already have
  `~/Documents/Indoor Trainer` and no `Cranker` folder keep using the old one (`settings._data_dir`); nothing is moved.
  `settings.migrate_legacy_dirs()` (run once at startup, source checkouts only, guarded by a key that
  `reset_all` keeps) pins the old `<project>/rides` / `<project>/workouts` when they hold files and no folder
  was chosen, so existing data doesn't vanish. Nothing is moved.
  `MainWindow._change_rides_dir` switches it live by updating `ride_view.rides_dir`,
  `rides_view._rides_dir`, and `results_log.path`, then re-runs autosave recovery and FIT backfill. Existing
  rides aren't moved. Update that method if another component starts caching the folder.
- The repo, the `QSettings` store, the bundle id (`com.indoor-trainer.app`) and the spec's file name keep the old name
  on purpose. Changing the store would lose everyone's settings.

## Self-update

- `packaging/launch.py` has the hidden modes: `--version-check` (does the unpacked app load?), `--finish-update`
  (run by the *new* copy from the work folder: wait for the old process, swap, open, roll back) and `--self-update`
  (presses the button, for `scripts/test_update.py`). An already installed version starts the swap, so its command
  lines, the release file names and the app's name (`APP_NAME`, used for the bundle, folder and exe) must keep working.
  The rename to Cranker broke that once, knowingly: versions up to 2027.1.2.3 refuse the update ("Indoor Trainer.app"
  isn't in it), stay as they are and offer the download page. `install.sh` / `install.ps1` replace them.
- The new app gets `--after-update <marker>` and must write its pid at once and "up" when its window shows
  (`updater.started`), otherwise the old version is put back and opened with `--update-failed`.
- Windows: nothing may keep a handle on the old folder, hence the DLL directory, working directory and environment
  handling in `_spawn`. Never `os.kill(pid, 0)` there; it ends the process.
- Mac builds are ad-hoc signed, so macOS asks for Bluetooth again after each update. Signing every build with one
  self-made certificate would keep the permission (tried on macOS 26; not done yet).
- There is no separate signing key: whoever can publish a release can update everyone.
- `install.sh` / `install.ps1` (README's quick install) fetch the latest release, so changes to them go live as soon as
  they're on `main`. `scripts/test_install.py` runs them on a packaged build; the build workflows do that too.
- After changing any of this, run a real update with packaged builds (`scripts/test_update.py`); the build workflows do.

## Conventions

- Match surrounding style. Comments are sparse and explain non-obvious "why" (hardware quirks, UX incidents).
- ERG only by design: no sim/slope mode.
- Keep BLE parsing in the `ble/` clients and pure logic (`runner`, `physics`, stats) free of Qt so it stays
  easy to reason about.

## Known limitations

- The Dock tooltip shows "Python" when launched via `uv run trainer` (name comes from the launching bundle);
  only the Dock icon is customised. The packaged `.app` from `trainer-build` shows the right name and icon.
- Air density and drivetrain loss in `physics.py` aren't user-configurable (only mass, CdA, Crr are).
- Changing the rides folder during an active ride sends that ride's files to the new folder.
