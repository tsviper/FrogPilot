"""Checks that the RAV4's angle steering lets go before a fast wheel faults the EPS. Usage: python3 test_rav4_fast_wheel.py /path/to/FrogPilot"""
import re, sys
from pathlib import Path
source = (Path(sys.argv[1]) / "selfdrive/car/toyota/carcontroller.py").read_text()
ns = {}
exec("\n".join(re.findall(r"^(?:LTA_FAST_\w+|MAX_STEER_RATE) = .*$", source, re.M)) + "\n" + re.search(r"^class LtaFastWheel:.*?(?=^\S)", source, re.M | re.S).group(0), ns)
FAULT = 16  # 50 Hz frames, the shortest fault seen in the recordings took 0.33 s

def run(rates, active=True):
  u = ns["LtaFastWheel"](); on = []
  for r in rates:
    u.update(active and not u.release_frames, r); on.append(active and u.release_frames == 0)
  return on

for sign in (1, -1):
  on = run([sign * 150] * 100); assert on.index(False) == 9 and not any(on[9:]), "lets go after 0.2 s and stays off while the wheel is fast"
  on = run([sign * 150] * 30 + [0] * 30); assert not any(on[9:30]) and all(on[30:]), "steers again as soon as the wheel slows down"
assert run([150] * 10 + [0] * 10)[9:15] == [False] * 5 + [True], "off for at least 0.1 s"
assert all(run([99] * 500)), "normal steering must not be touched"
assert all(run(([150] * 9 + [0] * 9) * 20)), "short flicks must not be touched"
on = run(([150] * 5 + [90]) * 20); assert on.index(False) < FAULT, "a short dip doesn't hide a fast wheel"
u = ns["LtaFastWheel"]()
for _ in range(200): u.update(False, 300); assert u.release_frames == 0 and u.fast_frames == 0, "nothing to do while not steering"
assert re.search(r"lat_active = lat_active and self.lta_fast_wheel.release_frames == 0\n", source)
print("PASS")
