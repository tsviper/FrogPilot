import importlib.util, sys, types, tempfile, json
from pathlib import Path

# Stub openpilot modules the profile code imports
for name in ["openpilot", "openpilot.common", "openpilot.frogpilot", "openpilot.frogpilot.common"]:
  sys.modules[name] = types.ModuleType(name)
swaglog = types.ModuleType("openpilot.common.swaglog")
swaglog.cloudlog = types.SimpleNamespace(warning=lambda *a: None, exception=lambda *a: (_ for _ in ()).throw(AssertionError(a)))
sys.modules["openpilot.common.swaglog"] = swaglog

spec = importlib.util.spec_from_file_location("vp", sys.argv[1])
vp = importlib.util.module_from_spec(spec); spec.loader.exec_module(vp)


class FakeParams:
  def __init__(self): self.d = {}
  def get(self, k): return self.d.get(k)
  def put(self, k, v): self.d[k] = v if isinstance(v, bytes) else str(v).encode()
  def remove(self, k): self.d.pop(k, None)


SETTINGS = {"LaneChange", "Theme"}
RAV4_VIN, SUB_VIN = "2T3RWRFV0PW000001", "1GNSKJKC0KR000002"
root = Path(tempfile.mkdtemp())
p = FakeParams()

# Device currently set up for the RAV4
p.put("LaneChange", b"1"); p.put("Theme", b"frog"); p.put("CalibrationParams", b"rav4-cal"); p.put("CarParamsPersistent", b"rav4-cp")

# 1) First boot in RAV4: adopt current state, no change
assert vp.switch_vehicle_profile(p, RAV4_VIN, "TOYOTA_RAV4_TSS2", root, SETTINGS) is False
assert vp.read_active(root) == RAV4_VIN
assert vp.active_profile_name(root) == "Toyota RAV4"

# 2) Same car again: nothing happens
assert vp.switch_vehicle_profile(p, RAV4_VIN, "TOYOTA_RAV4_TSS2", root, SETTINGS) is False

# 3) Move to Suburban (never seen): calibration reset, toggles kept as a start
assert vp.switch_vehicle_profile(p, SUB_VIN, "CHEVROLET_SUBURBAN_CC", root, SETTINGS) is True
assert p.get("CalibrationParams") is None and p.get("CarParamsPersistent") is None
assert p.get("LaneChange") == b"1"
assert vp.active_profile_name(root) == "Chevrolet Suburban"

# Drive the Suburban: user changes toggles, calibration learned, card writes CarParams
p.put("LaneChange", b"0"); p.put("CalibrationParams", b"sub-cal"); p.put("CarParamsPersistent", b"sub-cp")

# 4) Back to RAV4: Suburban saved, RAV4 restored
assert vp.switch_vehicle_profile(p, RAV4_VIN, "TOYOTA_RAV4_TSS2", root, SETTINGS) is True
assert p.get("LaneChange") == b"1" and p.get("CalibrationParams") == b"rav4-cal" and p.get("CarParamsPersistent") == b"rav4-cp"
assert p.get("Theme") == b"frog"

# 5) Back to Suburban: its own toggles and calibration
assert vp.switch_vehicle_profile(p, SUB_VIN, "CHEVROLET_SUBURBAN_CC", root, SETTINGS) is True
assert p.get("LaneChange") == b"0" and p.get("CalibrationParams") == b"sub-cal" and p.get("CarParamsPersistent") == b"sub-cp"

# 6) Unreadable VIN falls back to fingerprint; mock/unknown car is ignored
assert vp.profile_key("0" * 17, "CHEVROLET_SUBURBAN_CC") == "CHEVROLET_SUBURBAN_CC"
assert vp.switch_vehicle_profile(p, "", "MOCK", root, SETTINGS) is False

# 7) Renamed car keeps its custom name across saves
info = root / SUB_VIN / "profile.json"
d = json.loads(info.read_text()); d["name"] = "Suburban"; info.write_text(json.dumps(d))
vp.switch_vehicle_profile(p, RAV4_VIN, "TOYOTA_RAV4_TSS2", root, SETTINGS)
assert json.loads(info.read_text())["name"] == "Suburban"

# 8) A failure inside never raises (car must still start)
swaglog.cloudlog.exception = lambda *a: None
assert vp.switch_vehicle_profile(p, SUB_VIN, "X", Path("/proc/forbidden"), SETTINGS) is False
print("all tests passed", sorted(x.name for x in root.iterdir()))
