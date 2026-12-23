# tsviper fork: handoff notes

Read this first. This branch holds notes, tests and tools only. It is separate from `FrogPilot`, so nothing here reaches the comma.

## Goal
One comma 3X moves between two cars, a Chevrolet Suburban without adaptive cruise (`CHEVROLET_SUBURBAN_CC`) and a Toyota RAV4 Hybrid
(`TOYOTA_RAV4_TSS2_2023`). Each car's FrogPilot settings, calibration and learned values load by themselves at startup.
The owner isn't a coder: explain things simply and give steps they can follow.

## Rules
1. **Ask the owner before pushing to `FrogPilot`.** The comma updates from that branch. Work on another branch.
2. This repository is public. Never commit VINs, names, locations, addresses, keys, backups, logs or settings from a real device.
   The VINs in the tests are made up.
3. Make a full backup (below) before every upgrade, reinstall or reset.
4. Keep the branch name `FrogPilot`: FrogPilot's code treats that name as the release channel.
5. Never create a repository named `openpilot` on this account. The installer (`installer.comma.ai/tsviper/FrogPilot`) always clones that
   name, and it works only because GitHub forwards it here. If that breaks, an install sits at 0%.
6. Never bypass the panda's safety rules.
7. The release is prebuilt: Python changes only, and no new `Params` names, because they are compiled in. That is why profiles are plain files.

## State (Dec 22, 2026)
Base: FrogPilot's Oct 31, 2026 release, commit `2f6c13c` (openpilot 0.9.7). Everything after it on `FrogPilot` is ours.

| Checked | Result |
| --- | --- |
| Suburban: profile, calibration, steering | Works on the road |
| First switch, Suburban to RAV4, with prepared settings | Works in the real car: all settings loaded, calibrated, steered |
| Suburban's learned values saved during that switch | Yes, read back from the device |
| Switching back to the Suburban | Works in the truck: all 294 settings, calibration, auto tune, delay and steer ratio came back exactly |
| Restore after a wipe | Passes on the comma in a temporary folder, both cars. Never needed for real yet |
| Welcome title with the car's name | Ran on the comma against both cars' data. On `FrogPilot`, not yet seen on screen |
| RAV4 pull after a corner | Works on the road (`3204561`, two drives, up to 53 mph) |
| RAV4 "Steering Temporarily Unavailable" after a corner | Works on the road (`bdebf25`): no lockout in an 8 minute drive with many corners, up to 45 mph |
| Boot logo with both cars | Installed and copied to `/usr/comma/bg.jpg` |
| Stock openpilot look instead of frogs | New files load on the comma. On `FrogPilot` (`c1b73bc`), not yet seen on screen |

## What we changed, and why
See all of it with `git diff 2f6c13c origin/FrogPilot`. Use this net difference, not the single commits: some of those were experiments
that later commits remove.

| # | File | Change | Needed because |
| --- | --- | --- | --- |
| 1 | `frogpilot/common/vehicle_profiles.py` (new) | Saves, loads and switches profiles | The feature itself |
| 2 | `selfdrive/car/car_helpers.py` | `get_car()` switches right after `fingerprint()`, before `CarModel` is read, then reloads the toggles and re-reads the alpha longitudinal switch | This is the first moment the VIN is known. Any later and the new car overwrites the old car's settings |
| 3 | `selfdrive/locationd/calibrationd.py` | Waits for `CarParams` before reading the calibration | Otherwise it starts with the previous car's |
| 4 | `frogpilot/frogpilot_process.py`, `frogpilot/controls/lib/curve_speed_controller.py` | Reads the learned curves again once the car is known | They were loaded before the switch |
| 5 | `selfdrive/controls/lib/events.py`, `selfdrive/controls/controlsd.py`, `frogpilot/controls/lib/frogpilot_events.py` | Welcome alert: title "<car> profile loaded", then calibration and who controls the speed, or a reboot request | The owner wants to see which car loaded |
| 6 | `selfdrive/car/gm/values.py` | `K2_CC_CAR` leaves out the Suburban | This truck's own buttons use the standard checksum |
| 7 | `selfdrive/car/gm/values.py`, `selfdrive/car/gm/carcontroller.py` | `NO_SPEED_BUTTON_CAR`: no set speed presses on the Suburban | The truck ignores them, see below |
| 8 | `selfdrive/car/toyota/carcontroller.py` | `LtaUnwind`: lets go of the steering for up to half a second after a corner the driver steered or helped with | The RAV4 kept pulling into the turn, see below |
| 9 | `selfdrive/car/toyota/carcontroller.py` | `LtaFastWheel`: lets go of the steering while the wheel spins fast | The power steering locked openpilot out for 2 seconds, see below |
| 10 | `frogpilot/assets/other_images/frogpilot_boot_logo.jpg` | Boot logo with the owner's two cars | The owner wants it kept through every update |
| 11 | `selfdrive/assets/img_spinner_*.png`, `frogpilot/assets/toggle_icons/icon_frog.svg`, `frogpilot/system/the_pond/assets/img/`, theme defaults in `frogpilot/common/frogpilot_variables.py` | openpilot's own look | The owner doesn't want frogs, but wants every FrogPilot feature. Keep it through every update |
| 12 | `RELEASES.md` | Our own change log on top | The update screen showed openpilot's notes from June 2024 |

### How a switch works
- The key is the VIN, or the fingerprint if the VIN can't be read. If it is unreadable once, the profile saved for that model is reused.
- Same car: nothing happens. Different car: save the old car's live values, mark `switching:<key>`, load the new car's, mark it active.
- A car's newest values are only in the live params until the comma moves to another car. An empty-looking profile for the car in use is normal.
- An unfinished switch is redone at the next start, and its mixed state is never saved. Any error is caught and startup goes on.
- A car's first start loads `/data/vehicle_profiles_prepared/<car model>/` if it exists (a FrogPilot settings backup folder, with `NoUploads`
  written as `1`: the value `True` found in the owner's zips reads as off). Without it, general toggles are kept and calibration, forced
  car model and steering tuning are cleared.
- `SECRET_KEYS` (map keys, favorites) are shared by all cars and are in neither the profiles nor the full backup.
- The driving model, video quality, Konik, upload and logging settings start before the car is known. If they differ between the cars, the
  alert asks for a reboot. They are the same in both cars today.

### Learned values, per car
`CalibrationParams`, `LiveParameters` (steer ratio, stiffness, centering), `LiveDelay`, `LiveTorqueParameters` (auto tune), and the Curve Speed
Control values. `CarParamsPersistent` must travel with them: the learners compare it with the current car and drop their values if it differs.
- Suburban: torque control. GM isn't in torqued's `ALLOWED_CARS`, so auto tune is only used because "Force Auto Tune" is on.
- RAV4: angle control (LTA, `steerControlType` angle, logged as `angleState`), so `LiveTorqueParameters` stays empty and "Force Auto Tune"
  does nothing. That is not a fault. PID or torque tuning advice for other RAV4s doesn't apply to this one.

## Speed control
- **Suburban:** the driver sets the speed with the truck's cruise and does all the braking. Keep "Disable openpilot Longitudinal Control" off:
  engaging relies on the CC-only code path. The truck may ignore openpilot's cancel button too.
- **RAV4:** Toyota's own adaptive cruise. openpilot could only take over through the alpha switch, which disables the radar and normally
  automatic emergency braking. Leave it off.

### Suburban cruise buttons: already tried, don't repeat
FrogPilot can press the cruise buttons to follow the car ahead ("redneck cruise"). It never worked on this truck, with the stock comma 3X
camera harness.
- The offset checksum was ignored. Single presses, six-message held presses (`72e0704`) and the eight timings of a road test (`269f600`: up to
  six messages between two of the truck's, and a counter of its own) were ignored too: 129 presses, none blocked by the panda, no reaction.
- The messages were identical to the driver's own. The set speed follows the driver's press within about 0.15 s.
- No other message on the bus was found that carries the press. The likely reason is that the engine computer gets the buttons another way.
- The panda allows only one MAIN press per startup, so a parked test proves nothing.
- `FrogAi/FrogPilot` branch `FrogPilot-GM-CSLC` presses buttons on the camera bus, only for GM cars that have adaptive cruise. It leaves this truck out.
- Only try again if someone reports it working on the same truck and harness.

### RAV4: pull into the turn after a corner
- Cause: the angle command may only unwind at `ANGLE_RATE_LIMIT_DOWN` (18 deg/s at 5 m/s, 13 deg/s from 25 m/s). The wheel returns faster, so
  the old command drags it back into the turn. On a recorded drive 9 degrees was wanted while 33 was sent.
- The panda enforces the same limit. Never raise it. The PID integrator resets proposed for openpilot don't apply: this car has no integrator.
- Fix: when the command is over 5 degrees further into the turn than both the wheel and the desired angle, drop the request. The command
  then follows the wheel, which the panda requires while inactive, and steering resumes from there.
- The owner wants it only after corners they steer or help with, never in lane keeping, on highways or in corners openpilot takes alone.
  So the driver must have pushed the wheel into the turn, past 30 degrees, in the last 2 seconds, and it never starts above 40 mph.
- Check the 30 degrees with `steeringAngleDeg` alone. The torque sensor's offset can be large and made a highway curve look like a corner.
- It must not react when the driver turns the other way or into a corner (command near center, wheel already turned). An early version did.
- Replay of that drive: 3.5 s of dragging in the corner exits became 0, with no extra panda violations and all other messages the same.
  The replay ran the old and new `CarController` on the recorded `carState` and `carControl`, on the comma. Do this again after any change:
  it found mistakes the tests missed.
- The steering computer accepts several short releases in one corner. The first drives had some, without a fault caused by them.
- More turning force isn't possible: the panda limits the angle rate, 1500 of motor torque, 150 of driver torque and 95 degrees.
- openpilot 0.11 moved the 2019-21 RAV4 to torque control. This model stays on angle control, in 1.0 too.
- FrogPilot 0.10.3 still has the same limit and no fix. There the file is `opendbc_repo/opendbc/car/toyota/carcontroller.py`.

### RAV4: "Steering Temporarily Unavailable" after a corner
- Cause: the wheel moves at 100 deg/s or more, usually spinning back after a corner, while LTA is requested. After 0.33 to 0.39 seconds
  `LTA_STATE` goes to 21 or 25, then 9 for 2 seconds. Seen 11 times in three drives, 2 of them before `LtaUnwind` existed.
- Some fast stretches with the request on lasted up to 1.7 seconds without a fault. With the request off there was never one, up to 3.9 seconds.
- openpilot already avoids this for torque steering (`common_fault_avoidance`), but not for angle steering.
- Fix: after 0.2 seconds at 100 deg/s or more, drop the request for at least 0.1 seconds and until the wheel is slower. It has no speed
  limit or driver check: the command itself is limited to 18 deg/s, so lane keeping never gets there.
- Replay of all three drives: longest fast stretch with the request on 1.68 s before, 0.18 s after. No extra panda violations, no change
  above 40 mph.
- First drive with it: it let go about 30 times at 100 deg/s or more, with no EPS fault. The three drives before had 11 faults.
- To check after a drive: `steerFaultTemporary` in `carState` should stay false in corners.
- "Take Control, Turn Exceeds Steering Limit" is something else, and correct. It came twice on that drive, when the road bent the other way
  and the wheel had to move faster than the angle rate limit allows. Don't hide it.
- "CAN Error" right after switching the car off in park is only the car going to sleep.

### Tuning Level
Keep it on Developer (3) in both cars. Below that, `get_value()` ignores settings of a higher level, such as `AdvancedLateralTune` and
`ForceAutoTune`, so the car steers differently. It was found on 2 in the Suburban once and set back.

### Stock look
- The loading screen pictures are openpilot v0.9.7's originals. They were the only pictures under `selfdrive/assets` that FrogPilot replaced.
- The file names stay the same, because the compiled menus and the web page load them by name.
- The defaults of `ColorScheme`, `IconPack`, `SignalAnimation`, `SoundPack`, `WheelIcon`, `HolidayThemes` and the startup messages are now stock.
  That only matters after a reset or fresh install. Settings that exist are kept.
- Names in the compiled menus ("FrogPilot", "Frog Hops") stay. Changing them means rebuilding `selfdrive/ui/ui`.

### Change log
- The update screen shows only the top section of `RELEASES.md`, up to the first empty line. Ours go above openpilot's.
- Add a section on top with every push to `FrogPilot`: title "My FrogPilot (date, topic)", a line of `=`, then a few `* ` lines in plain words
  for the owner. No empty line inside a section, no private information. `test_change_log.py` checks it.

### Boot logo
- `update_boot_logo()` copies `frogpilot_boot_logo.jpg` to `/usr/comma/bg.jpg` at startup when it differs, so replacing that one file is enough.
  It shows from the second start after an install. 0.10.3 uses the same file and name.
- The file must be a 1080 x 2160 JPEG with the picture turned 90 degrees clockwise. Every new release brings FrogPilot's own back: put ours in again.

## Full backup and restore
`comma_backup.py` runs on the owner's computer. It includes the car in use, every other car, calibration and auto tune.
FrogPilot's own backups have the current car's settings only.

Files are named `MyFork-Full-Backup-<date>-<time>.tar.gz`, so the owner can tell them from FrogPilot's own. The owner keeps them in a folder
called "My Fork (tsviper) Backups" on their computer, with a read-me that lists each one. After a new backup, add a line for it there. They
only work with this fork, and they never go into the repository.

If SSH says the comma's host key changed, it may only be an old entry for that address. Make sure it is the owner's comma before continuing.
`COMMA_SSH_OPTIONS` passes extra options to `ssh`, for example another `UserKnownHostsFile`.
```
python3 comma_backup.py backup  <comma address> <folder>
python3 comma_backup.py check   <comma address> <backup file>
python3 comma_backup.py restore <comma address> <backup file>
```
- The comma must be on, the car off, and SSH enabled. The files contain VINs: keep them out of git. The owner keeps them with their other
  comma files, next to a copy of the tool.
- After a wipe: install, enable SSH and add the GitHub key again, restore, then start the car. The restore removes `active`, so the next start
  loads the profile of whichever car the comma is in. It also works if the wiped comma was already started once.
- The replaced profiles stay in `/data/vehicle_profiles_before_restore` until the next restore.
- Not included: driving models and themes (they download again), map keys, Tailscale, Wi-Fi and recordings.
- Moving the comma's mount means calibrating again, whatever is restored.

## Upgrading to a new FrogPilot release
Check `FrogAi/FrogPilot` branch `FrogPilot`. If its newest commit is still `2f6c13c`, there is nothing to do.

1. Make a full backup.
2. Branch from the new release. Never merge: every release is one fresh commit.
3. Try the net change:
   `git diff --binary 2f6c13c origin/FrogPilot > ours.patch` (`--binary` is needed for the pictures), then `git apply --3way ours.patch` on the new branch.
   - If it applies, read each hook in its new surroundings anyway.
   - If the files are gone, it is the rebuild below: port change by change from the table above.
4. Run every test here. Update a test only when FrogPilot really moved something, never just to make it pass.
5. Check for private information, ask the owner, push to `FrogPilot`, let them install while parked, then check on the device: the commit, the
   profile, calibration, that all processes run, and both cars' settings.
6. If the profiles didn't survive, restore the backup.
7. Update the base commit in this file.

### The rebuild (openpilot 0.10.3, seen Dec 22, 2026 on `FrogPilot-Testing`, `2c26c8c`)
The patch does NOT apply there. Four of our files moved and the rest changed around our lines. It is a port of about 480 lines, most of them in
`vehicle_profiles.py`. Expect real work and a careful parked test, not a copy. Places found, which may still move before the release:

| Ours | There |
| --- | --- |
| `get_car()` hook | `opendbc_repo/opendbc/car/car_helpers.py`, after `fingerprint()` and before `params.get("CarModel")`. It is called from `selfdrive/car/card.py`, which already read `AlphaLongitudinalEnabled` and `CarParamsCache` by then: check both for the previous car's values |
| Startup alert | `selfdrive/selfdrived/events.py` (`custom_startup_alert`, extra `personality` argument), added in `selfdrive/selfdrived/selfdrived.py` |
| Welcome alert seen check | `frogpilot_events.py` now goes by the alert's type, so our `is_startup_alert` is probably not needed |
| Curve reload | `frogpilot/frogpilot_process.py`, at `waiting_for_car_params` |
| `calibrationd.py` wait | Same file, changed around it |
| GM changes | `opendbc_repo/opendbc/car/gm/values.py` and `carcontroller.py`. `K2_CC_CAR` still contains the Suburban, so take it out again |

Known traps there:
- openpilot 1.0 resets the calibration as soon as the device moves to a different car (commaai/openpilot #39171, #39172). That may undo our
  restored calibration: check which runs first, and that the restored one survives.
- The operating system belongs to the release: 0.9.7 needs AGNOS 10.1, the testing branch 16, openpilot 1.0 needs 20.8 (which starts about 3 times
  faster). Don't put a newer one under 0.9.7: the prebuilt files are made for 10.1, and the launcher reinstalls the version it expects.
- `Params.get()` looks typed (text, numbers, JSON) instead of always bytes. `vehicle_profiles.py` compares and stores bytes, so rework its
  reads and writes, and convert what profiles saved by 0.9.7 contain.
- `ExperimentalLongitudinalEnabled` is now `AlphaLongitudinalEnabled`.
- `LiveParametersV2` is a new learned value: add it to `CALIBRATION_KEYS`. Check for others.
- `frogpilot_backups.py` no longer has `read_settings_backup`, which translates renamed settings. Find what replaced it.
- `get_frogpilot_toggles` and how toggles reach other processes changed: rework `reload_toggles`.
- Auto tune comes back only if torqued's `VERSION`, the fingerprint and the car's base tuning are unchanged. Calibration may start over by design.
  Tell the owner that before they upgrade. Settings should carry over either way.

## Checking the comma over SSH
Never run `git status` or anything else that writes inside `/data/openpilot/.git` on the device. The launcher skips a downloaded update, without
saying so, if anything in `.git` is newer than `.overlay_init`. Use `git rev-parse HEAD` (reads only), or set `GIT_OPTIONAL_LOCKS=0`. If an
install is skipped, check, download and install again after the restart.

## Tests
On a computer, with `R` as the path to a checkout of the code:
```
python3 test_vehicle_profiles.py  $R/frogpilot/common/vehicle_profiles.py
python3 test_power_loss.py        $R/frogpilot/common/vehicle_profiles.py
python3 test_reboot_prompt.py     $R/frogpilot/common/vehicle_profiles.py
python3 test_car_switching.py     $R      (optional: two settings backup zips, which must never be committed)
python3 test_prepared_settings.py $R      (same)
python3 test_curve_reload.py      $R
python3 test_gm_buttons.py        $R
python3 test_speed_presses_off.py $R
python3 test_rav4_unwind.py       $R
python3 test_rav4_fast_wheel.py   $R
python3 test_change_log.py        $R
```
With the comma on and the car off. It works in a temporary folder and changes nothing real:
```
python3 test_backup_on_comma.py <comma address> <backup file>
```
The tests don't run `controlsd`, `frogpilot_process` or the screen. Only a real device exercises those.
