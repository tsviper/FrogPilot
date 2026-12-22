"""Checks settings prepared ahead of time for a car's first start.
Usage: python3 test_prepared_settings.py /path/to/FrogPilot [suburban_backup.zip rav4_backup.zip]"""
import sys
from pathlib import Path
import os; os.sync = lambda: None  # hundreds of swaps; real syncs only make this slow
exec(Path(__file__).with_name("test_car_switching.py").read_text().split("# Suburban first, then")[0])


def prepare(root, settings, model=RAV[1]):
  folder = root.with_name(f"{root.name}_prepared") / model; folder.mkdir(parents=True)
  for k, v in settings.items(): (folder / k).write_bytes(v)
def new_root(): return tmp() / "vehicle_profiles"
CAR_ONLY = (*vp.PROFILE_CAR_KEYS, *vp.CAR_STOCK_KEYS)
rav4 = {k: v for k, v in state(RAV).items() if k in KEYS}

# The RAV4 starts with its own settings, none of the Suburban's learned values, and shared keys are left alone
p, root = state(SUB), new_root(); cache = P(p); suburban = P(p); prepare(root, {**rav4, "MapboxPublicKey": b"other"})
go(p, SUB, root, cache); assert p == suburban                                   # the prepared folder changes nothing here
assert go(p, RAV, root, cache) is True
assert all(p[k] == rav4[k] for k in rav4) and p["MapboxPublicKey"] == b"shared"
assert not any(k in p or k in cache for k in CAR_ONLY)
# Later changes made in the RAV4 win over the prepared settings, and the Suburban is untouched
p["LaneChangeTime"] = b"changed"; go(p, SUB, root, cache); assert p == suburban
go(p, RAV, root, cache); assert p["LaneChangeTime"] == b"changed"

# Wrong car, or an unknown model: ignored, same as a new car without prepared settings
for files, cand in (({**rav4, "CarModel": b"TOYOTA_COROLLA"}, True), (rav4, False)):
  p, root = state(SUB), new_root(); prepare(root, files); go(p, SUB, root); assert go(p, RAV, root, cand=cand) is True
  assert "SteerRatio" not in p and "CarModel" not in p and p["LaneChangeTime"] == suburban["LaneChangeTime"]


# Power cut at every write during the first RAV4 start: the next start always ends in the same place
class Cut(BaseException): pass
class Dying(P):
  left = None
  def _tick(self):
    if self.left is not None:
      if self.left == 0: raise Cut
      self.left -= 1
  def put(self, k, v): self._tick(); super().put(k, v)
  def remove(self, k): self._tick(); super().remove(k)
want = None; cuts = 0
for left in (None, *range(0, 2000)):
  p, root = Dying(state(SUB)), new_root(); prepare(root, rav4); go(p, SUB, root); p.left = left
  try: go(p, RAV, root); done = True
  except Cut: done = False
  p.left = None
  if left is None: want = dict(p); continue
  if done: break
  cuts += 1; go(p, RAV, root); assert dict(p) == want, left
  if left % 25 == 0: go(p, SUB, root); assert dict(p) == dict(suburban), left
assert cuts > 200 and done

if len(sys.argv) > 3:
  load = lambda f: P({i.split("/")[-1]: z.read(i) for z in [zipfile.ZipFile(f)] for i in z.namelist() if not i.endswith("/")})
  a, b = load(sys.argv[2]), load(sys.argv[3]); own = lambda d: {k: v for k, v in d.items() if k in KEYS and v}
  p, root = P(a), new_root(); prepare(root, b); go(p, SUB, root); go(p, RAV, root); assert own(p) == own(b), "rav4"
  go(p, SUB, root); assert own(p) == own(a), "suburban"; print("own backups ok")
print(f"prepared settings tests passed, {cuts} power cuts")
