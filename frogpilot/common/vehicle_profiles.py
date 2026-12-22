#!/usr/bin/env python3
"""
Vehicle profiles (tsviper fork).

Lets one comma device move between cars without manual toggle restores or recalibration.
Each car gets a profile folder keyed by its VIN (or its fingerprint when the VIN is unreadable):

  /data/vehicle_profiles/<key>/settings/      FrogPilot settings, same format as a "Settings Backups" folder
  /data/vehicle_profiles/<key>/calibration/   calibration + learned values + the car's saved CarParams
  /data/vehicle_profiles/<key>/profile.json   human readable info
  /data/vehicle_profiles/active               key of the car the current settings belong to ("switching:<key>" mid-swap)

Optional, put there by hand before a car's first start:
  /data/vehicle_profiles_prepared/<car model>/   a "Settings Backups" folder that car starts with, instead of the last car's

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
# What Curve Speed Control learned from how this car is driven
LEARNED_KEYS = ("CalibratedLateralAcceleration", "CalibrationProgress", "CurvatureData", "MaxLateralAcceleration")
# "openpilot Longitudinal Control (Alpha)": turns off automatic emergency braking on some cars, so it starts off in a new one
CAR_CHOICE_KEYS = ("ExperimentalLongitudinalEnabled",)
# CAR_KEYS stay last: they tell which car the rest belongs to, so they're the last thing cleared
PROFILE_CAR_KEYS = CALIBRATION_KEYS + LEARNED_KEYS + CAR_CHOICE_KEYS + CAR_KEYS

# FrogPilot settings that describe one specific car. They must never be carried over into a car seen for the first time:
# a forced car model would make the device treat it as the previous car, and the rest are steering, gas and brake values
# tuned for it.
CAR_IDENTITY_KEYS = ("CarMake", "CarModel", "CarModelName")
CAR_ONLY_OFF_KEYS = ("DisableOpenpilotLongitudinal", "ForceAutoTune", "ForceAutoTuneOff", "ForceFingerprint", "ForceTorqueController")
CAR_TUNING_KEYS = ("LongitudinalActuatorDelay", "StartAccel", "SteerDelay", "SteerFriction", "SteerKP", "SteerLatAccel", "SteerRatio",
                   "StopAccel", "StoppingDecelRate", "VEgoStarting", "VEgoStopping")
# The car's factory value for each of those. FrogPilot compares the two to tell whether a value was customized.
CAR_STOCK_KEYS = tuple(f"{key}Stock" for key in CAR_TUNING_KEYS)

VIN_UNKNOWN = "0" * 17
MOCK_CANDIDATE = "MOCK"

PROFILE_LOADED = "profile loaded"


def _log(msg):
  print(f"[vehicle_profiles] {msg}")
  cloudlog.warning(f"vehicle_profiles: {msg}")


def _vin_known(vin):
  return bool(vin) and len(vin) == 17 and vin != VIN_UNKNOWN


def profile_key(vin, candidate):
  key = vin if _vin_known(vin) else candidate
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


def _previous_car(params):
  """(vin, fingerprint) of the car this device last drove, or None if it isn't known"""
  data = params.get("CarParamsPersistent")
  if not data:
    return None
  try:
    from cereal import car
    with car.CarParams.from_bytes(data) as CP:
      return None if CP.carName == "mock" else (CP.carVin, CP.carFingerprint)
  except Exception:
    return None


def _is_other_car(params, previous, vin, candidate):
  if previous is None:
    return False
  if _vin_known(vin) and _vin_known(previous[0]):
    return vin != previous[0]
  # A forced car model is saved as the fingerprint, so it says nothing about which car it really was
  return bool(candidate) and params.get("ForceFingerprint") != b"1" and previous[1] != candidate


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
  _dump_keys(params, PROFILE_CAR_KEYS + CAR_STOCK_KEYS, tmp / "calibration")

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
  for k in CAR_IDENTITY_KEYS + CAR_TUNING_KEYS + CAR_STOCK_KEYS:
    _remove_setting(params, k, params_cache)


def load_profile(params, key, settings_keys, root=PROFILES_PATH, params_cache=None):
  profile = root / key

  # Clear calibration first: if anything below fails, the car recalibrates instead of using another car's values
  reset_calibration(params, params_cache)

  settings = _read_settings(profile / "settings")
  for k in CAR_IDENTITY_KEYS + CAR_TUNING_KEYS:
    if k not in settings:
      _remove_setting(params, k, params_cache)
      if k in CAR_TUNING_KEYS:
        # Without its own value, a leftover factory value would make FrogPilot use 0 instead of this car's default
        _remove_setting(params, f"{k}Stock", params_cache)

  apply_settings(params, {k: v for k, v in settings.items() if k in settings_keys}, params_cache)

  calibration_dir = profile / "calibration"
  for k in PROFILE_CAR_KEYS + CAR_STOCK_KEYS:
    path = calibration_dir / k
    if path.is_file():
      params.put(k, path.read_bytes())


def read_prepared_settings(candidate, root, settings_keys):
  """Settings put on the device ahead of time for a car that hasn't been seen yet, or {} if there are none for this one"""
  # Next to the profiles, not inside, so it's never mistaken for one
  folder = root.with_name(f"{root.name}_prepared") / str(candidate)
  if not candidate or not folder.is_dir():
    return {}
  try:
    settings = _read_settings(folder)
    if settings.get("CarModel") != str(candidate).encode():
      _log(f"prepared settings for {candidate} belong to another car, ignored")
      return {}
    return {k: v for k, v in settings.items() if k in settings_keys}
  except Exception:
    cloudlog.exception("vehicle_profiles: could not read the prepared settings")
    return {}


def apply_settings(params, settings, params_cache=None):
  for setting, value in settings.items():
    if value:
      if params.get(setting) != value:
        params.put(setting, value)
    else:
      _remove_setting(params, setting, params_cache)


def reset_calibration(params, params_cache=None):
  for k in PROFILE_CAR_KEYS:
    _remove_setting(params, k, params_cache)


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
    previous_candidate = None
    calibration_reset = False
    if first_run:
      # Usually the current state belongs to this car, but the device may have been moved before profiles existed
      previous = _previous_car(params)
      if _is_other_car(params, previous, vin, candidate):
        if candidate and params.get("CarModel") == str(candidate).encode():
          # The settings were already set up for this car, for example from a backup. Only what was learned is the other car's.
          reset_calibration(params, params_cache)
          calibration_reset = True
        else:
          active_key, previous_candidate = profile_key(*previous), str(previous[1])
          first_run = False
    different_car = not first_run

    if settings_keys is None:
      settings_keys = get_settings_keys()

    if first_run:
      # First boot with this feature: the current settings and calibration belong to the car we are in now
      save_profile(params, new_key, settings_keys, candidate, root)
      write_active(new_key, root)
      _log(f"first run, created profile for {candidate}{', calibration reset' if calibration_reset else ''}")
      return calibration_reset

    if complete and active_key is not None:
      try:
        save_profile(params, active_key, settings_keys, previous_candidate, root)
      except Exception:
        # Keep going with the copy saved earlier: this car must still not run on the other car's calibration
        cloudlog.exception("vehicle_profiles: could not save the previous car")

    _write_state(f"{SWITCHING_PREFIX}{new_key}", root)

    if (root / new_key).is_dir():
      load_profile(params, new_key, settings_keys, root, params_cache)
      _log(f"switched from {active_key} to {new_key} ({candidate}), profile loaded")
    else:
      # Never seen this car: use the settings prepared for it, or keep the general toggles as a starting point.
      # Either way, nothing that belongs to the other car stays.
      prepared = read_prepared_settings(candidate, root, settings_keys)
      reset_calibration(params, params_cache)
      reset_car_settings(params, params_cache)
      apply_settings(params, prepared, params_cache)
      save_profile(params, new_key, settings_keys, candidate, root)
      _log(f"switched from {active_key} to new car {new_key} ({candidate}), calibration reset{', prepared settings loaded' if prepared else ''}")

    write_active(new_key, root)
    return True

  except Exception:
    cloudlog.exception("vehicle_profiles: switch failed, continuing with current settings")
    if different_car:
      try:
        params.put("ForceFingerprint", b"0")
        reset_calibration(params, params_cache)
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


def _calibrated(params):
  from cereal import log
  data = params.get("CalibrationParams")
  if not data:
    return False
  with log.Event.from_bytes(data) as event:
    return event.liveCalibration.calStatus == log.LiveCalibrationData.Status.calibrated


def status_line(candidate, openpilot_longitudinal, params=None):
  """The line under "<car> profile loaded": is it calibrated, and who controls the speed. It must never stop the car from starting."""
  try:
    if params is None:
      from openpilot.common.params import Params
      params = Params()
    if not _calibrated(params):
      return "Not calibrated yet, drive to finish"

    from openpilot.selfdrive.car.gm.values import NO_SPEED_BUTTON_CAR
    if candidate in NO_SPEED_BUTTON_CAR:
      return "Calibrated, you control speed and braking"
    if openpilot_longitudinal:
      return "Calibrated, openpilot controls speed"
    return "Calibrated, the car's cruise controls speed"
  except Exception:
    cloudlog.exception("vehicle_profiles: could not read the status")
    return "Always keep hands on wheel and eyes on road"


def is_startup_alert(text1, text2):
  """True for the welcome messages that name the loaded profile, see custom_startup_alert in events.py"""
  return text1.endswith(PROFILE_LOADED) or text2.endswith(PROFILE_LOADED)
