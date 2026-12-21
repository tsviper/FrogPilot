#!/usr/bin/env python3
"""
Vehicle profiles (tsviper fork).

Lets one comma device move between cars without manual toggle restores or recalibration.
Each car gets a profile folder keyed by its VIN (or its fingerprint when the VIN is unreadable):

  /data/vehicle_profiles/<key>/settings/      FrogPilot settings, same format as a "Settings Backups" folder
  /data/vehicle_profiles/<key>/calibration/   calibration + learned values + the car's saved CarParams
  /data/vehicle_profiles/<key>/profile.json   human readable info
  /data/vehicle_profiles/active               key of the car the current settings belong to ("switching:<key>" mid-swap)

At startup, after the car is identified and before anything else learns which car it is, switch_vehicle_profile()
compares the car with the active one. Same car: nothing happens. Different car: the current state is saved into the
previous car's profile, then this car's profile is loaded (or calibration starts fresh for a car seen for the first time).

Every step is wrapped so a problem here can never stop the car from starting; the worst case is
that the car recalibrates.
"""
import json
import os
import re
import shutil
import time

from pathlib import Path

from openpilot.common.swaglog import cloudlog

PROFILES_PATH = Path("/data/vehicle_profiles")
ACTIVE_FILE = "active"
SWITCHING_PREFIX = "switching:"
# In memory, so a reboot clears it. Also cleared at every start, because turning the car off and on applies the changes too.
REBOOT_FILE = Path("/dev/shm/vehicle_profiles_reboot")
# Read before the car is identified: the driving model, video quality, upload server and logging
STARTUP_TOGGLES = ("model", "use_higher_bitrate", "use_konik_server", "no_logging", "uploads_disabled")

# Tied to how the device sits on this car's windshield and how this car steers
CALIBRATION_KEYS = ("CalibrationParams", "LiveDelay", "LiveParameters", "LiveTorqueParameters")
# Lets the torque and lag learners recognise the car on the next drive (they compare against CarParamsPrevRoute)
CAR_KEYS = ("CarParamsPersistent", "FrogPilotCarParamsPersistent")
PROFILE_CAR_KEYS = CALIBRATION_KEYS + CAR_KEYS

# FrogPilot settings that describe one specific car. They must never be carried over into a car seen for the first time:
# a forced car model would make the device treat it as the previous car, and the rest are steering values tuned for it.
CAR_IDENTITY_KEYS = ("CarMake", "CarModel", "CarModelName")
CAR_ONLY_OFF_KEYS = ("DisableOpenpilotLongitudinal", "ForceAutoTune", "ForceAutoTuneOff", "ForceFingerprint", "ForceTorqueController")
CAR_TUNING_KEYS = ("SteerDelay", "SteerFriction", "SteerKP", "SteerLatAccel", "SteerRatio")

VIN_UNKNOWN = "0" * 17
MOCK_CANDIDATE = "MOCK"


def _log(msg):
  print(f"[vehicle_profiles] {msg}")
  cloudlog.warning(f"vehicle_profiles: {msg}")


def profile_key(vin, candidate):
  key = vin if vin and len(vin) == 17 and vin != VIN_UNKNOWN else candidate
  return re.sub(r"[^A-Za-z0-9_-]", "_", str(key or "UNKNOWN"))


def friendly_name(candidate):
  # "TOYOTA_RAV4_TSS2" -> "Toyota RAV4", "CHEVROLET_SUBURBAN_CC" -> "Chevrolet Suburban"
  if not candidate:
    return None
  words = str(candidate).split("_")
  brand = words[0].title()
  if len(words) == 1:
    return brand
  model = words[1]
  model = model if any(c.isdigit() for c in model) else model.title()
  return f"{brand} {model}"


def active_profile_name(root=PROFILES_PATH):
  try:
    key = read_active(root)
    if not key:
      return None
    info = json.loads((root / key / "profile.json").read_text())
    return (info.get("name") or friendly_name(info.get("car")) or "")[:30] or None
  except Exception:
    return None


def get_settings_keys():
  from openpilot.frogpilot.common import frogpilot_variables
  # Secrets (map keys, accounts, destinations) stay the same in every car
  return set(frogpilot_variables.SETTINGS_BACKUP_KEYS) - set(frogpilot_variables.SECRET_KEYS)


def _read_state(root):
  """Returns (key, complete). complete is False when a switch to that car was started but never finished."""
  try:
    state = (root / ACTIVE_FILE).read_text().strip()
  except FileNotFoundError:
    return None, True
  if state.startswith(SWITCHING_PREFIX):
    return state[len(SWITCHING_PREFIX):] or None, False
  return state or None, True


def _write_state(state, root):
  # One file, replaced in one step, so a power cut leaves either the old or the new state and never a mix
  tmp = root / f"{ACTIVE_FILE}.tmp"
  tmp.write_text(state)
  os.sync()
  tmp.replace(root / ACTIVE_FILE)
  os.sync()


def read_active(root=PROFILES_PATH):
  return _read_state(root)[0]


def write_active(key, root=PROFILES_PATH):
  _write_state(key, root)


def _saved_profiles(root):
  return [path for path in root.iterdir() if path.is_dir() and path.suffix not in (".tmp", ".old")]


def _recover_profiles(root):
  # A power cut between the two renames in save_profile leaves only the previous copy: put it back
  for old in root.glob("*.old"):
    final = old.with_suffix("")
    if final.is_dir():
      shutil.rmtree(old, ignore_errors=True)
    else:
      old.rename(final)


def _profile_car(profile):
  try:
    return json.loads((profile / "profile.json").read_text()).get("car")
  except Exception:
    return None


def resolve_key(vin, candidate, active_key, root):
  """If the VIN can't be read this time, reuse the profile already saved for this model instead of making a new one."""
  key = profile_key(vin, candidate)
  if not candidate or key != profile_key(None, candidate):
    return key

  matches = [path.name for path in _saved_profiles(root) if _profile_car(path) == str(candidate)]
  if active_key in matches:
    return active_key
  return matches[0] if len(matches) == 1 else key


def _dump_keys(params, keys, destination):
  destination.mkdir(parents=True, exist_ok=True)
  for key in keys:
    value = params.get(key)
    if value is not None:
      (destination / key).write_bytes(value)


def save_profile(params, key, settings_keys, candidate=None, root=PROFILES_PATH):
  final = root / key
  tmp = root / f"{key}.tmp"
  shutil.rmtree(tmp, ignore_errors=True)

  _dump_keys(params, settings_keys, tmp / "settings")
  _dump_keys(params, PROFILE_CAR_KEYS, tmp / "calibration")

  try:
    previous = json.loads((final / "profile.json").read_text())
  except Exception:
    previous = {}

  info = {"key": key, "saved": time.strftime("%Y-%m-%d %H:%M:%S")}
  info["car"] = candidate or previous.get("car")
  # "name" is what the welcome message shows; edit profile.json on the device to rename a car
  info["name"] = previous.get("name") or friendly_name(info["car"])
  (tmp / "profile.json").write_text(json.dumps(info, indent=2))

  # The new copy is fully on disk before the previous one is touched, and the previous one is kept until the swap is done
  old = root / f"{key}.old"
  os.sync()
  if final.is_dir():
    shutil.rmtree(old, ignore_errors=True)
    final.rename(old)
  tmp.rename(final)
  os.sync()
  shutil.rmtree(old, ignore_errors=True)


def _read_settings(settings_dir):
  try:
    from openpilot.frogpilot.common import frogpilot_backups
    # Same reader FrogPilot uses for its own backups, so keys renamed by a FrogPilot update still carry over
    return frogpilot_backups.read_settings_backup(settings_dir)
  except Exception:
    return {path.name: path.read_bytes() for path in settings_dir.iterdir() if path.is_file()}


def _remove_setting(params, key, params_cache):
  # FrogPilot refills missing settings from its cache at the next boot, so clear it there too
  params.remove(key)
  if params_cache is not None:
    params_cache.remove(key)


def reset_car_settings(params, params_cache=None):
  for k in CAR_ONLY_OFF_KEYS:
    params.put(k, b"0")
  for k in CAR_IDENTITY_KEYS + CAR_TUNING_KEYS:
    _remove_setting(params, k, params_cache)


def load_profile(params, key, settings_keys, root=PROFILES_PATH, params_cache=None):
  profile = root / key

  # Clear calibration first: if anything below fails, the car recalibrates instead of using another car's values
  reset_calibration(params)

  settings = _read_settings(profile / "settings")
  for k in CAR_IDENTITY_KEYS + CAR_TUNING_KEYS:
    if k not in settings:
      _remove_setting(params, k, params_cache)

  for setting, value in settings.items():
    if setting not in settings_keys:
      continue
    if value:
      if params.get(setting) != value:
        params.put(setting, value)
    else:
      _remove_setting(params, setting, params_cache)

  calibration_dir = profile / "calibration"
  for k in PROFILE_CAR_KEYS:
    path = calibration_dir / k
    if path.is_file():
      params.put(k, path.read_bytes())


def reset_calibration(params):
  for k in PROFILE_CAR_KEYS:
    params.remove(k)


def switch_vehicle_profile(params, vin, candidate, root=PROFILES_PATH, settings_keys=None, params_cache=None):
  """
  Returns True when settings or calibration were changed for a different car.

  Safe against losing power at any point:
    1. save the previous car while "active" still names it (its live values are untouched)
    2. mark "active" as switching: from here the live values are a mix and are never saved into any profile
    3. load this car
    4. mark "active" as this car
  A switch that never reached step 4 is redone at the next start.
  """
  different_car = False
  try:
    REBOOT_FILE.unlink(missing_ok=True)

    # candidate is None when the car isn't recognised automatically. The VIN alone is still enough to tell cars apart.
    if candidate == MOCK_CANDIDATE or (not candidate and profile_key(vin, None) == "UNKNOWN"):
      return False

    root.mkdir(parents=True, exist_ok=True)
    _recover_profiles(root)

    active_key, complete = _read_state(root)
    new_key = resolve_key(vin, candidate, active_key, root)

    if complete and active_key == new_key:
      return False

    first_run = active_key is None and not _saved_profiles(root)
    different_car = not first_run

    if settings_keys is None:
      settings_keys = get_settings_keys()

    if first_run:
      # First boot with this feature: the current settings and calibration belong to the car we are in now
      save_profile(params, new_key, settings_keys, candidate, root)
      write_active(new_key, root)
      _log(f"first run, created profile for {candidate}")
      return False

    if complete and active_key is not None:
      try:
        save_profile(params, active_key, settings_keys, root=root)
      except Exception:
        # Keep going with the copy saved earlier: this car must still not run on the other car's calibration
        cloudlog.exception("vehicle_profiles: could not save the previous car")

    _write_state(f"{SWITCHING_PREFIX}{new_key}", root)

    if (root / new_key).is_dir():
      load_profile(params, new_key, settings_keys, root, params_cache)
      _log(f"switched from {active_key} to {new_key} ({candidate}), profile loaded")
    else:
      # Never seen this car: keep the general toggles as a starting point, but nothing that belongs to the other car
      reset_calibration(params)
      reset_car_settings(params, params_cache)
      save_profile(params, new_key, settings_keys, candidate, root)
      _log(f"switched from {active_key} to new car {new_key} ({candidate}), calibration reset")

    write_active(new_key, root)
    return True

  except Exception:
    cloudlog.exception("vehicle_profiles: switch failed, continuing with current settings")
    if different_car:
      try:
        params.put("ForceFingerprint", b"0")
        reset_calibration(params)
      except Exception:
        cloudlog.exception("vehicle_profiles: could not reset calibration")
    return different_car


def reload_toggles(current_toggles):
  """
  Recompute FrogPilot's toggles for the car that was just loaded.

  By now the driving model and a few other processes are already running with the previous car's choice, and they can't
  change until the next start. Those toggles stay as they are for this drive, so every process agrees on what is actually
  running, and the welcome message asks for a reboot.
  """
  try:
    from openpilot.frogpilot.common import frogpilot_variables
    toggles = frogpilot_variables.FrogPilotVariables().frogpilot_toggles

    changed = [k for k in STARTUP_TOGGLES if getattr(toggles, k, None) != getattr(current_toggles, k, None)]
    if changed:
      for k in (*STARTUP_TOGGLES, "model_name"):
        if hasattr(current_toggles, k):
          setattr(toggles, k, getattr(current_toggles, k))
      frogpilot_variables.params_memory.put("FrogPilotToggles", json.dumps(toggles.__dict__))
      _log(f"reboot needed to apply: {', '.join(changed)}")
      REBOOT_FILE.touch()

    return toggles
  except Exception:
    cloudlog.exception("vehicle_profiles: could not reload toggles")
    current_toggles.force_fingerprint = False
    return current_toggles


def reboot_needed():
  return REBOOT_FILE.is_file()
