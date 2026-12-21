"""Compares the cruise button messages openpilot sends with the ones recorded from the Suburban's own steering wheel.
Usage: python3 test_gm_buttons.py /path/to/FrogPilot"""
import ast, re, sys, types
from pathlib import Path

repo = Path(sys.argv[1])
values_source = (repo / "selfdrive/car/gm/values.py").read_text()
k2 = set(re.findall(r"CAR\.(\w+)", re.search(r"^K2_CC_CAR = (.*)$", values_source, re.M).group(1)))
node = next(n for n in ast.parse((repo / "selfdrive/car/gm/gmcan.py").read_text()).body if getattr(n, "name", "") == "create_buttons")
scope = {"K2_CC_CAR": k2}
exec(compile(ast.Module(body=[node], type_ignores=[]), "gmcan.py", "exec"), scope)

class Packer:  # same layout as ASCMSteeringButton in the DBC
  def make_can_msg(self, name, bus, v):
    c = v["SteeringButtonChecksum"] & 0xfff
    return bytes([0, 0, v["DistanceButton"] << 6, v["ACCAlwaysOne"], v["RollingCounter"], v["ACCButtons"] << 4 | c >> 8, c & 0xff]).hex()

# (button, counter): message from the car. 1 = none, 2 = resume/faster, 3 = set/slower, 5 = main
WHEEL = {(1, 0): "000000010010ff", (1, 1): "000000010115ee", (1, 2): "00000001021add", (1, 3): "00000001031fcc",
         (2, 0): "000000010020ef", (2, 1): "000000010125de", (2, 2): "00000001022acd", (2, 3): "00000001032fbc",
         (3, 0): "000000010030df", (3, 1): "000000010135ce", (3, 2): "00000001023abd", (3, 3): "00000001033fac",
         (5, 0): "000000010050bf", (5, 1): "000000010155ae", (5, 2): "00000001025a9d", (5, 3): "00000001035f8c"}
CP = types.SimpleNamespace(carFingerprint="CHEVROLET_SUBURBAN_CC")
wrong = {k: (scope["create_buttons"](Packer(), CP, 0, k[1], k[0]), v) for k, v in WHEEL.items() if scope["create_buttons"](Packer(), CP, 0, k[1], k[0]) != v}
assert not wrong, f"{len(wrong)} of {len(WHEEL)} button messages differ from the car's own: {wrong}"
print(f"all {len(WHEEL)} button messages match the Suburban's own")
