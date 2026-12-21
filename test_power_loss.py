"""Cuts the power at every single step of a car swap, reboots in either car, and checks nothing got mixed up.
Usage: python3 test_power_loss.py /path/to/frogpilot/common/vehicle_profiles.py"""
import importlib.util, os, shutil, sys, tempfile, types
from pathlib import Path

for name in ["openpilot", "openpilot.common", "openpilot.frogpilot", "openpilot.frogpilot.common"]:
  sys.modules[name] = types.ModuleType(name)
log = types.ModuleType("openpilot.common.swaglog")
log.cloudlog = types.SimpleNamespace(warning=lambda *a: None, exception=lambda *a: None)
sys.modules["openpilot.common.swaglog"] = log
spec = importlib.util.spec_from_file_location("vp", sys.argv[1])
vp = importlib.util.module_from_spec(spec); spec.loader.exec_module(vp)
vp._log = lambda msg: None

class PowerCut(BaseException): pass
class Budget:
  left = None
  def step(self):
    if self.left is not None:
      if self.left == 0: raise PowerCut
      self.left -= 1
B = Budget()

class Params:
  def __init__(self, d): self.d = d
  def get(self, k): return self.d.get(k)
  def put(self, k, v): B.step(); self.d[k] = v
  def remove(self, k): B.step(); self.d.pop(k, None)

def wrap(obj, name):
  real = getattr(obj, name)
  def f(*a, **k): B.step(); return real(*a, **k)
  setattr(obj, name, f)
for n in ("write_text", "write_bytes", "rename", "replace", "unlink", "mkdir"): wrap(Path, n)
real_rmtree = shutil.rmtree
def rmtree(path, ignore_errors=False):  # deletes file by file, so it can be cut halfway
  path = Path(path)
  if not path.exists(): return
  for f in sorted(path.rglob("*"), reverse=True):
    B.step(); f.rmdir() if f.is_dir() else os.unlink(f)
  B.step(); path.rmdir()
vp.shutil = types.SimpleNamespace(rmtree=rmtree)
vp.os = types.SimpleNamespace(sync=lambda: None)

S = {"LaneChange", "Theme", "Speed", *vp.CAR_IDENTITY_KEYS, *vp.CAR_ONLY_OFF_KEYS, *vp.CAR_TUNING_KEYS}
CARS = {"rav": ("2T3RWRFV0PW000001", "TOYOTA_RAV4_TSS2"), "sub": ("1GNSKJKC0KR000002", "CHEVROLET_SUBURBAN_CC")}
def state(c): return {**{k: f"{c}-{k}".encode() for k in S}, **{k: f"{c}-{k}".encode() for k in vp.PROFILE_CAR_KEYS}}
def boot(d, root, car): return vp.switch_vehicle_profile(Params(d), *CARS[car], root=root, settings_keys=S)
def calib(d): return {k: v for k, v in d.items() if k in vp.PROFILE_CAR_KEYS}

def base(known):
  root = Path(tempfile.mkdtemp()); d = state("rav"); boot(d, root, "rav")
  if known:
    boot(d, root, "sub"); d.clear(); d.update(state("sub")); boot(d, root, "rav")
  return root, d

checks = 0
for known in (True, False):
  cut = 0
  while True:
    done = False
    for nxt in ("rav", "sub"):
      B.left = None
      root, d = base(known)
      B.left = cut
      try: boot(d, root, "sub"); done = True
      except PowerCut: pass
      B.left = None
      boot(d, root, nxt)                                      # power back, in either car
      if nxt == "rav": assert d == state("rav"), (known, cut, d)
      elif known: assert d == state("sub"), (known, cut, d)
      else: assert not calib(d), (known, cut, d)              # new car: must never have the RAV4's calibration
      if not known and nxt == "sub": d.clear(); d.update(state("sub"))
      other = "sub" if nxt == "rav" else "rav"                # then swap again and back
      boot(d, root, other)
      if other == "rav" or known: assert d == state(other), (known, cut, other, d)
      else: assert not calib(d)
      boot(d, root, nxt)
      assert d == state(nxt), (known, cut, nxt, d)
      checks += 1
      real_rmtree(root)
    if done: break
    cut += 1
  print(f"{'known' if known else 'new'} car: {cut} power cut points ok")

# Disk errors (not power cuts) during a swap: never raises, and never leaves the other car's calibration
root, d = base(True)
n = 0
while True:
  root, d = base(True)
  p = Params(d); seen = [0]
  put = p.put
  def bad(k, v):
    seen[0] += 1
    if seen[0] == n + 1: raise OSError("disk")
    put(k, v)
  p.put = bad
  r = vp.switch_vehicle_profile(p, *CARS["sub"], root=root, settings_keys=S)
  assert r is True and not any(v.startswith(b"rav") for v in calib(d).values())
  if seen[0] <= n: break
  boot(d, root, "sub"); assert d == state("sub")             # next start finishes the job
  n += 1

# One unreadable VIN must not create a second profile or a recalibration
root, d = base(True)
assert vp.switch_vehicle_profile(Params(d), "0" * 17, CARS["rav"][1], root=root, settings_keys=S) is False and d == state("rav")
assert vp.switch_vehicle_profile(Params(d), "0" * 17, CARS["sub"][1], root=root, settings_keys=S) is True and d == state("sub")
# Lost "active" file must not overwrite a saved profile
root, d = base(True); (root / "active").unlink(); d.clear(); d.update(state("junk"))
boot(d, root, "rav"); assert d == state("rav")
# A forced car model and steering tuning stay with their own car
root = Path(tempfile.mkdtemp()); d = state("rav"); d["ForceFingerprint"] = b"1"; cache = Params(dict(d))
def go(car, cand=True):
  v, c = CARS[car]
  return vp.switch_vehicle_profile(Params(d), v, c if cand else None, root=root, settings_keys=S, params_cache=cache)
go("rav"); assert go("sub", cand=False) is True               # new car that isn't recognised automatically
assert d["ForceFingerprint"] == b"0" and "CarModel" not in d and "CarModel" not in cache.d and "SteerRatio" not in d
d["CarModel"] = b"sub-model"; d["ForceFingerprint"] = b"1"
go("rav"); assert d["CarModel"] == b"rav-CarModel" and d["ForceFingerprint"] == b"1" and d["SteerRatio"] == b"rav-SteerRatio"
go("sub", cand=False); assert d["CarModel"] == b"sub-model" and "SteerRatio" not in d
print(f"all passed, {checks} power cut scenarios, {n} disk error points")
