"""Checks when the RAV4's angle steering lets go after a corner. Usage: python3 test_rav4_unwind.py /path/to/FrogPilot"""
import re, sys
from pathlib import Path
source = (Path(sys.argv[1]) / "selfdrive/car/toyota/carcontroller.py").read_text()
assert re.search(r"^from openpilot.common.conversions import Conversions as CV$", source, re.M)
ns = {"CV": type("CV", (), {"MPH_TO_MS": 0.44704})}
exec("\n".join(re.findall(r"^LTA_UNWIND_\w+ = .*$", source, re.M)) + "\n" + re.search(r"^class LtaUnwind:.*?(?=^\S)", source, re.M | re.S).group(0), ns)
RATE = 0.26  # deg per 50 Hz frame the command may unwind above 25 m/s, the slowest case

def drive(wheel_rate, desired_rate, start=50., side=1, frames=300, fix=True, active=True, hands=True, v=10., offset=0.):
  """Wheel and desired angle return to center at the given deg/s. Returns (frames dragging, longest release, releases)"""
  u = ns["LtaUnwind"](); command = wheel = desired = start; drag = longest = run = releases = 0; on = 99
  for _ in range(frames):
    wheel = max(0., wheel - wheel_rate / 50); desired = max(0., desired - desired_rate / 50)
    if fix: u.update(active, side * command + offset, side * wheel + offset, side * desired + offset, side * wheel, side * 200. * hands, hands, v)
    if u.frames:
      assert u.frames > 1 or on >= 5, 'request flickers'
      releases += u.frames == 1; run += 1; on = 0; command = wheel
    else:
      run = 0; on += 1; command = max(desired, command - RATE); drag += min(command - wheel, command - desired) > 5.5
    longest = max(longest, run)
  return drag, longest, releases

for side in (1, -1):
  old, new = drive(60, 60, side=side, fix=False), drive(60, 60, side=side); print("corner exit, side", side, "old", old, "new", new)
  assert old[0] > 50 and new[0] <= 10 and new[1] <= 25
  for offset in (-40., 40.): assert drive(60, 60, side=side, offset=offset) == new, "a sensor offset must change nothing"
assert drive(10, 10)[2] == 0, "a slow return the command can follow must not be touched"
assert drive(60, 60, start=4.)[2] == 0, "small lane keeping corrections must not be touched"
assert drive(60, 60, active=False)[2] == 0

assert drive(60, 60, hands=False)[2] == 0, "a corner openpilot steered itself must not be touched"
assert drive(60, 60, start=25.)[2] == 0, "hands on the wheel in a highway curve must not be touched"
for offset in (-40., 0., 40.):
  assert drive(60, 60, start=25., offset=offset)[2] == 0 and drive(60, 60, v=20., offset=offset)[2] == 0, "never at highway speed"
assert drive(300, 300)[1] <= 25

for command in (1., -1., -10.):  # both the driver and openpilot turn into a corner, the command is still near center
  for offset in (-3., 0., 3.):
    u = ns["LtaUnwind"]()
    for _ in range(50):
      u.update(True, command + offset, -116. + offset, -115. + offset, -116., -200., True, 6.)
      assert u.frames == 0, "entering a corner must not be touched"

u = ns["LtaUnwind"](); step = u.update
u.update = lambda a, c, w, d, t=200., p=True: step(a, c, w, d, w, t, p, 10.)
for _ in range(6): u.update(True, 40., 40., 40.)  # the driver takes the corner
u.update(True, 12., -75., 5.); assert u.frames == 0, "driver turning hard the other way"
u.update(True, 20., 40., 38.); assert u.frames == 0, "driver turning further into the turn"
u.update(True, 20., 5., 30.); assert u.frames == 0, "openpilot still wants the turn"
u.update(True, 28., 4., 6.); assert u.frames == 1
for _ in range(10): u.update(True, 4., 4., 6.)
assert u.frames == 0, "steers again once the wheel is there"
for _ in range(6): u.update(True, 40., 40., 40.)
u.update(True, 40., 20., 0.)
for _ in range(24): u.update(True, 20., 20., 0.)
assert u.frames == 25; u.update(True, 20., 20., 0.); assert u.frames == 0, "never lets go for more than half a second"

u = ns["LtaUnwind"]()
u.update(True, 40., 40., 40., 40., 200., True, 10.)
for _ in range(99): u.update(True, 40., 40., 40., 40., 0., False, 10.)
u.update(True, 40., 20., 0., 20., 0., False, 10.); assert u.frames == 0, "more than 2 seconds after the driver's corner"
u = ns["LtaUnwind"]()
u.update(True, 40., 40., 40., 40., -200., True, 10.); u.update(True, 40., 20., 0., 20., -200., True, 10.); assert u.frames == 0, "driver only held against openpilot"
print("PASS")
