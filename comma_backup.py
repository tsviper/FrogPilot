#!/usr/bin/env python3
"""Full backup of every car on the comma: settings, calibration and everything learned (auto tune). Runs on a computer.

  python3 comma_backup.py backup  <comma address> <folder>          save a new backup file in that folder
  python3 comma_backup.py restore <comma address> <backup file>     put it back, also after a wipe and reinstall
  python3 comma_backup.py check   <comma address> <backup file>     show what a restore would load, without changing anything

The comma has to be on, with the car off, SSH enabled, and the vehicle profiles version of FrogPilot installed.
FrogPilot's own backups leave out calibration, auto tune and every car but the current one. This doesn't.

Backup files hold the cars' VINs. Keep them private and never commit them.
"""
import base64
import io
import os
import subprocess
import sys
import tarfile
import time

from pathlib import Path

PYTHON = "/usr/local/pyenv/versions/3.11.4/bin/python3"

# Runs on the comma. ACTION is set in front of it.
DEVICE = r'''
import json, os, shutil, sys, tarfile, tempfile
from pathlib import Path
sys.path.insert(0, "/data/openpilot"); os.chdir("/data/openpilot"); sys.dont_write_bytecode = True
out = os.fdopen(os.dup(1), "wb"); os.dup2(2, 1)   # only the backup itself may reach the real output
from openpilot.common.params import Params
from openpilot.frogpilot.common import vehicle_profiles as vp

def say(*text): print(*text, file=sys.stderr, flush=True)
def stop(text): say(f"STOPPED: {text}"); sys.exit(1)
root = vp.PROFILES_PATH; prepared = root.with_name(f"{root.name}_prepared")
live = Params(); keys = vp.get_settings_keys()
if live.get_bool("IsOnroad"): stop("turn the car off first")
work = Path(tempfile.mkdtemp(dir="/data", prefix=".profile_backup_"))   # same disk as the profiles, so it can be moved in one step

def describe(folder, note=""):
  info = json.loads((folder / "profile.json").read_text())
  learned = [k for k in vp.CALIBRATION_KEYS + vp.LEARNED_KEYS if (folder / "calibration" / k).is_file()]
  say(f"  {info.get('name')}: {len(list((folder / 'settings').iterdir()))} settings, {len(learned)} learned files, "
      f"calibration {'included' if 'CalibrationParams' in learned else 'MISSING'}{note}")

try:
  if ACTION == "backup":
    active, complete = vp._read_state(root)
    if not complete: stop("a car switch is unfinished. Start the car once, turn it off, and try again")
    if not active: stop("no car profile yet. Start the car once first")
    copy = work / root.name
    shutil.copytree(root, copy, ignore=shutil.ignore_patterns("*.tmp", "*.old"))
    # The current car's newest values are only in the live settings, so they are saved into the copy. The comma itself isn't changed.
    vp.save_profile(live, active, keys, None, copy)
    say("Backed up:")
    for folder in sorted(vp._saved_profiles(copy)): describe(folder, " (car in use now)" if folder.name == active else "")
    if prepared.is_dir(): shutil.copytree(prepared, work / prepared.name)
    with tarfile.open(fileobj=out, mode="w|gz") as tar:
      for folder in sorted(work.iterdir()): tar.add(folder, folder.name)
    out.close()
  else:
    with tarfile.open(fileobj=sys.stdin.buffer, mode="r|gz") as tar:
      tar.extractall(work, filter="data")
    copy = work / root.name
    profiles = vp._saved_profiles(copy) if copy.is_dir() else []
    if not profiles: stop("no car profiles in this file")
    for folder in profiles:
      if not (folder / "profile.json").is_file() or not (folder / "settings").is_dir(): stop("this file is damaged")
    say("In this backup:")
    for folder in sorted(profiles): describe(folder)
    if ACTION == "restore":
      # Without "active", the next start loads the profile of whichever car the comma is in instead of saving over it
      for name in (vp.ACTIVE_FILE, f"{vp.ACTIVE_FILE}.tmp"): (copy / name).unlink(missing_ok=True)
      os.sync()
      for new, current in ((copy, root), (work / prepared.name, prepared)):
        if not new.is_dir(): continue
        aside = current.with_name(f"{current.name}_before_restore")
        if current.is_dir():
          shutil.rmtree(aside, ignore_errors=True)
          current.rename(aside)
        new.rename(current)
      os.sync()
      say("Restored. Start the car while parked: it should show \"<car> profile loaded\".")
    else:
      say("Nothing was changed.")
finally:
  shutil.rmtree(work, ignore_errors=True)
'''


def run(host, action, data=None):
  # The program travels in the command itself, so the backup can use standard input and output
  code = base64.b64encode(f"ACTION = {action!r}\n{DEVICE}".encode()).decode()
  options = os.environ.get("COMMA_SSH_OPTIONS", "").split()
  command = ["ssh", "-o", "ConnectTimeout=8", *options, f"comma@{host}",
             f"PYTHONPATH=/data/openpilot {PYTHON} -c \"import base64; exec(base64.b64decode('{code}').decode())\""]
  return subprocess.run(command, input=data, stdin=subprocess.DEVNULL if data is None else None, stdout=subprocess.PIPE)


def main():
  if len(sys.argv) != 4 or sys.argv[1] not in ("backup", "restore", "check"):
    sys.exit(__doc__)
  action, host, path = sys.argv[1], sys.argv[2], Path(sys.argv[3]).expanduser()

  if action != "backup":
    sys.exit(run(host, action, path.read_bytes()).returncode)

  result = run(host, action)
  if result.returncode:
    sys.exit(f"The backup failed, nothing was saved (code {result.returncode})")
  with tarfile.open(fileobj=io.BytesIO(result.stdout)) as tar:
    count = sum(member.isfile() for member in tar)
  path.mkdir(parents=True, exist_ok=True)
  file = path / f"MyFork-Full-Backup-{time.strftime('%Y-%m-%d-%H%M%S')}.tar.gz"
  file.touch(mode=0o600)
  file.write_bytes(result.stdout)
  print(f"Saved {count} files to {file}")


if __name__ == "__main__":
  main()
