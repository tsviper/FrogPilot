# Vehicle profiles: handoff notes

Notes only. This branch is separate from `FrogPilot` so nothing here reaches the comma.

## Goal
Move one comma device between two cars (a Toyota and a GM) with each car's FrogPilot toggles and calibration
loading automatically at startup.

This repository is public. Never commit VINs, names, locations, keys, backups, logs or settings from a real device.
The VINs in the tests are made up.

## State (Dec 21, 2026)
- The patch is the three commits on branch `FrogPilot` on top of FrogPilot's Oct 31, 2026 release (`2f6c13c`): the original
  one, the fixes that keep each car's data apart, and the Suburban cruise button checksum.
- Offline tests pass, including a power cut at every step of a swap. The original commit ran on a comma 3X in the Suburban:
  profile created, calibration saved, steering worked. NOT yet tested: the two later commits, and any swap to the Toyota.
- The device installs and updates from `installer.comma.ai/tsviper/FrogPilot`.
  That installer always clones a repository named `openpilot`. `tsviper/openpilot` works only because GitHub forwards it to
  this one, so never create another repository with that name. A missing one looks like an install stuck at 0%.
  Anything pushed to `FrogPilot` can reach the car. Develop on another branch and push there only when the owner agrees.

## How it works
| File | Change |
| --- | --- |
| `frogpilot/common/vehicle_profiles.py` | New. Saves, loads and switches profiles in `/data/vehicle_profiles/<VIN>/` |
| `selfdrive/car/car_helpers.py` | `get_car()` switches profile right after fingerprinting, before `CarModel` is read, then reloads toggles |
| `selfdrive/locationd/calibrationd.py` | Waits for `CarParams` so it reads the right car's calibration |
| `selfdrive/controls/lib/events.py` | Startup alert shows "<car> profile loaded" |

- Key is the VIN, or the fingerprint if the VIN is unreadable. `active` holds the last car's key.
- Same car: no change. Different car: save the old car's state, load the new car's.
- First time in a car: keep general toggles, clear calibration, forced car model and steering tuning.
- `active` reads `switching:<key>` during a swap. An unfinished swap is redone at the next start, and its mixed state is never saved.
- VIN unreadable once: the profile already saved for that model is reused.
- API keys, favorites and other `SECRET_KEYS` are shared by both cars.
- Any error is caught and startup continues with the current settings.

## Constraints
- The release is prebuilt. Keep changes Python only.
- Param names are compiled in, so new `Params` keys cannot be added. That is why profiles are plain files.
- Keep the branch name `FrogPilot`: FrogPilot's code treats that name as the release channel.
- Do not commit `__pycache__`.
- Uninstalling erases `/data`, including `/data/toggle_backups` and the profiles. Copy them off first.

## Known gaps to look at
1. The driving model, High-Quality Recording and Konik server start before the car is identified. After a swap they stay on
   the previous car's choice for that drive, and the startup alert asks for a reboot. Using the same model in both cars avoids it.
2. The parts that need the comma's compiled code (`FrogPilotVariables`, `controlsd`, `frogpilot_process`) are not run by the
   tests. Only a real device exercises them.
3. FrogPilot's settings backups leave out the alpha longitudinal switch and factory tuning values. Profiles include them.

## Suburban cruise buttons
FrogPilot adds an offset to the button checksum for K2 trucks without adaptive cruise. The owner's Suburban uses the standard
checksum and ignored the offset presses, so `K2_CC_CAR` leaves it out here. Keep that when moving to a new release.
Speed control on this car needs "Disable openpilot Longitudinal Control" off, works above about 24 mph and can't brake.

## Updating to a new FrogPilot release
Fetch `FrogAi/FrogPilot`, branch from the new release, cherry-pick the patch commits, fix conflicts, run the tests,
then push. FrogPilot on openpilot 1.0 is a rebuild, so expect to rework the hooks then.

## Run the tests
`python3 test_vehicle_profiles.py /path/to/FrogPilot/frogpilot/common/vehicle_profiles.py`
`python3 test_power_loss.py /path/to/FrogPilot/frogpilot/common/vehicle_profiles.py`
`python3 test_reboot_prompt.py /path/to/FrogPilot/frogpilot/common/vehicle_profiles.py`
`python3 test_car_switching.py /path/to/FrogPilot` (optionally add two settings backup zips, which must never be committed)
`python3 test_curve_reload.py /path/to/FrogPilot`
`python3 test_gm_buttons.py /path/to/FrogPilot`
