"""Checks car swaps against FrogPilot's real settings lists and backup reader, not stand-ins.
Usage: python3 test_car_switching.py /path/to/FrogPilot [suburban_backup.zip rav4_backup.zip]"""
import ast, contextlib, importlib.util, json, sys, tempfile, types, zipfile
from pathlib import Path

repo = Path(sys.argv[1])
sys.dont_write_bytecode = True


def module(name, **values):
  m = types.ModuleType(name); m.__dict__.update(values); sys.modules[name] = m; return m


def fail(*a): raise AssertionError(a)


# The real modules need the comma's compiled code, so take the constants and functions used here straight from their source
def take(path, names, scope):
  for node in ast.parse((repo / path).read_text()).body:
    if isinstance(node, (ast.Assign, ast.AnnAssign)) or (isinstance(node, ast.FunctionDef) and node.name in names):
      if isinstance(node, ast.AnnAssign): node = ast.copy_location(ast.Assign(targets=[node.target], value=node.value), node)
      try: exec(compile(ast.Module(body=[node], type_ignores=[]), path, "exec"), scope)
      except (NameError, AttributeError): pass                        # needs compiled code: only matters if it's one we asked for
  assert names <= set(scope), names - set(scope)


for n in ("openpilot", "openpilot.common", "openpilot.frogpilot"): module(n)
module("openpilot.common.swaglog", cloudlog=types.SimpleNamespace(warning=lambda *a: None, exception=fail))
fv = module("openpilot.frogpilot.common.frogpilot_variables")
take("frogpilot/common/frogpilot_variables.py", {"SECRET_KEYS", "SETTING_LABELS", "SETTINGS_BACKUP_EXCLUDED_KEYS", "SETTINGS_BACKUP_KEYS", "RENAMED_KEYS"}, fv.__dict__)
fb = module("openpilot.frogpilot.common.frogpilot_backups", frogpilot_variables=fv)
take("frogpilot/common/frogpilot_backups.py", {"normalize_settings", "read_settings_backup"}, fb.__dict__)
module("openpilot.frogpilot.common", frogpilot_variables=fv, frogpilot_backups=fb)


class CarParams:  # CarParamsPersistent is "vin|fingerprint" here
  @staticmethod
  @contextlib.contextmanager
  def from_bytes(data):
    vin, fingerprint = data.decode().split("|")
    yield types.SimpleNamespace(carName="mock" if fingerprint == "MOCK" else "car", carVin=vin, carFingerprint=fingerprint)
module("cereal", car=types.SimpleNamespace(CarParams=CarParams))

spec = importlib.util.spec_from_file_location("vp", repo / "frogpilot/common/vehicle_profiles.py")
vp = importlib.util.module_from_spec(spec); spec.loader.exec_module(vp)
vp._log = lambda msg: None
vp.REBOOT_FILE = Path(tempfile.mkdtemp()) / "reboot"

# Every name used must exist in FrogPilot, because Params refuses unknown ones and the swap would be abandoned
source = (repo / "frogpilot/common/frogpilot_variables.py").read_text()
for key in (*vp.LEARNED_KEYS, *vp.CAR_CHOICE_KEYS, *vp.CAR_STOCK_KEYS, *vp.CAR_TUNING_KEYS, *vp.CAR_IDENTITY_KEYS, *vp.CAR_ONLY_OFF_KEYS):
  assert f'  ("{key}", ' in source, key
KEYS = vp.get_settings_keys()
assert set(vp.CAR_TUNING_KEYS + vp.CAR_IDENTITY_KEYS + vp.CAR_ONLY_OFF_KEYS) <= KEYS and not KEYS & fv.SECRET_KEYS


class P(dict):
  def put(self, k, v): self[k] = v
  def remove(self, k): self.pop(k, None)


SUB = ("1GNSKJKC0KR000002", "CHEVROLET_SUBURBAN_CC"); RAV = ("2T3RWRFV0PW000001", "TOYOTA_RAV4_TSS2_2023")
def cp(car): return "|".join(car).encode()
def state(car):
  d = P({k: f"{car[1]}-{k}".encode() for k in (*KEYS, *vp.PROFILE_CAR_KEYS, *vp.CAR_STOCK_KEYS)})
  d.update(CarModel=car[1].encode(), CarParamsPersistent=cp(car), ForceFingerprint=b"0", MapboxPublicKey=b"shared"); return d
def go(p, car, root, cache=None, cand=True): return vp.switch_vehicle_profile(p, car[0], car[1] if cand else None, root=root, params_cache=cache)
def tmp(): return Path(tempfile.mkdtemp())

# Suburban first, then a RAV4 it has never seen, then back and forth, through the real settings lists and reader
p, root = state(SUB), tmp(); cache = P(p); suburban = P(p)
assert go(p, SUB, root, cache) is False and p == suburban
assert go(p, RAV, root, cache) is True
for k in (*vp.PROFILE_CAR_KEYS, *vp.CAR_STOCK_KEYS, *vp.CAR_TUNING_KEYS, *vp.CAR_IDENTITY_KEYS):
  assert k not in p and k not in cache, k                           # gone, and FrogPilot can't refill it at the next boot
assert p["AccelerationProfile"] == suburban["AccelerationProfile"]   # general settings are kept as a start
rav4 = state(RAV); p.clear(); p.update(rav4); cache.clear(); cache.update(rav4)
for car, want in ((SUB, suburban), (RAV, rav4), (SUB, suburban)):
  assert go(p, car, root, cache) is True and p == want, {k for k in {*p, *want} if p.get(k) != want.get(k)}

# The alpha switch belongs to one car
p, root = state(SUB), tmp(); p["ExperimentalLongitudinalEnabled"] = b"1"
go(p, SUB, root); go(p, RAV, root); assert "ExperimentalLongitudinalEnabled" not in p
go(p, SUB, root); assert p["ExperimentalLongitudinalEnabled"] == b"1"

# A profile saved by the first version of this patch has no factory values: custom tuning must survive loading it
p, root = state(SUB), tmp(); go(p, SUB, root); go(p, RAV, root)
for k in vp.CAR_STOCK_KEYS: (root / SUB[0] / "calibration" / k).unlink()
p.update({k: b"rav4" for k in vp.CAR_STOCK_KEYS}); go(p, SUB, root)
assert all(p[k] == suburban[k] for k in vp.CAR_TUNING_KEYS) and all(p[k] == b"rav4" for k in vp.CAR_STOCK_KEYS)

# First start with profiles, but the device was last in the other car: its state is filed under that car
p, root = state(RAV), tmp()
assert go(p, SUB, root) is True and vp.read_active(root) == SUB[0] and "CalibrationParams" not in p and "SteerRatio" not in p
assert json.loads((root / RAV[0] / "profile.json").read_text())["car"] == RAV[1]
assert go(p, RAV, root) is True and p == state(RAV)
# ...unless this car's settings were already restored from a backup: keep them, drop only the calibration
p, root = state(SUB), tmp(); p["CarParamsPersistent"] = cp(RAV)
assert go(p, SUB, root) is True and p["SteerRatio"] == suburban["SteerRatio"] and "CalibrationParams" not in p
assert [x.name for x in vp._saved_profiles(root)] == [SUB[0]]
# ...and the same car is never mistaken for another one
for previous, now, forced in ((SUB, (SUB[0], "GMC_YUKON_CC"), b"0"), (("0" * 17, RAV[1]), SUB, b"1"), (("0" * 17, "MOCK"), SUB, b"0")):
  p, root = state(SUB), tmp(); p["CarParamsPersistent"] = cp(previous); p["ForceFingerprint"] = forced; before = P(p)
  assert go(p, now, root) is False and p == before

assert vp.is_startup_alert("Hop in", "Toyota RAV4 profile loaded") and vp.is_startup_alert("Car profile loaded", "Reboot") and not vp.is_startup_alert("", "x")

# Optional: the owner's own backups, never committed
if len(sys.argv) > 3:
  load = lambda f: P({i: z.read(i) for z in [zipfile.ZipFile(f)] for i in z.namelist() if not i.endswith("/")})
  a, b = load(sys.argv[2]), load(sys.argv[3]); own = lambda d: {k: v for k, v in d.items() if k in KEYS and v}
  p, root = P(a), tmp(); go(p, SUB, root); go(p, RAV, root); p.update(b)
  go(p, SUB, root); assert own(p) == own(a), "suburban"
  go(p, RAV, root); assert own(p) == own(b), "rav4"
  print(f"own backups ok: {len(own(a))} and {len(own(b))} settings")
print(f"car switching tests passed, {len(KEYS)} real settings")
