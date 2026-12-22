"""Checks when the RAV4's angle steering lets go after a corner. Usage: python3 test_rav4_unwind.py /path/to/FrogPilot"""
import re, sys
from pathlib import Path
source = (Path(sys.argv[1]) / "selfdrive/car/toyota/carcontroller.py").read_text()
ns = {}
exec("\n".join(re.findall(r"^LTA_UNWIND_\w+ = .*$", source, re.M)) + "\n" + re.search(r"^class LtaUnwind:.*?(?=^\S)", source, re.M | re.S).group(0), ns)
RATE = 0.26  # deg per 50 Hz frame the command may unwind above 25 m/s, the slowest case

def drive(wheel_rate, desired_rate, start=50., side=1, frames=300, fix=True, active=True):
  """Wheel and desired angle return to center at the given deg/s. Returns (frames dragging, longest release, releases)"""
  u = ns["LtaUnwind"](); command = wheel = desired = start; drag = longest = run = releases = 0
  for _ in range(frames):
    wheel = max(0., wheel - wheel_rate / 50); desired = max(0., desired - desired_rate / 50)
    if fix: u.update(active, side * command, side * wheel, side * desired)
    if u.frames:
      releases += u.frames == 1; run += 1; command = wheel
    else:
      run = 0; command = max(desired, command - RATE); drag += min(command - wheel, command - desired) > 5.5
    longest = max(longest, run)
  return drag, longest, releases

for side in (1, -1):
  old, new = drive(60, 60, side=side, fix=False), drive(60, 60, side=side); print("corner exit, side", side, "old", old, "new", new)
  assert old[0] > 50 and new[0] == 0 and new[1] <= 25
assert drive(10, 10)[2] == 0, "a slow return the command can follow must not be touched"
assert drive(60, 60, start=4.)[2] == 0, "small lane keeping corrections must not be touched"
assert drive(60, 60, active=False)[2] == 0

u = ns["LtaUnwind"]()
u.update(True, 12., -75., 5.); assert u.frames == 0, "driver turning hard the other way"
u.update(True, 20., 40., 38.); assert u.frames == 0, "driver turning further into the turn"
u.update(True, 20., 5., 30.); assert u.frames == 0, "openpilot still wants the turn"
u.update(True, 28., 4., 6.); assert u.frames == 1
for _ in range(10): u.update(True, 4., 4., 6.)
assert u.frames == 0, "steers again once the wheel is there"
u.update(True, 40., 20., 0.)
for _ in range(24): u.update(True, 20., 20., 0.)
assert u.frames == 25; u.update(True, 20., 20., 0.); assert u.frames == 0, "never lets go for more than half a second"
print("PASS")
