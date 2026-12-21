"""Usage: python3 test_reboot_prompt.py /path/to/frogpilot/common/vehicle_profiles.py"""
import importlib.util, json, sys, tempfile, types
from pathlib import Path

mods = {n: types.ModuleType(n) for n in ("openpilot", "openpilot.common", "openpilot.common.swaglog", "openpilot.frogpilot",
                                         "openpilot.frogpilot.common", "openpilot.frogpilot.common.frogpilot_variables")}
sys.modules.update(mods)
def fail(*a): raise AssertionError(a)
mods["openpilot.common.swaglog"].cloudlog = types.SimpleNamespace(warning=lambda *a: None, exception=fail)
fv = mods["openpilot.frogpilot.common.frogpilot_variables"]
mods["openpilot.frogpilot.common"].frogpilot_variables = fv
memory = {}
fv.params_memory = types.SimpleNamespace(put=memory.__setitem__)
class Variables:
  fresh = {}
  def __init__(self): self.frogpilot_toggles = types.SimpleNamespace(**self.fresh); memory["FrogPilotToggles"] = json.dumps(self.fresh)
fv.FrogPilotVariables = Variables

spec = importlib.util.spec_from_file_location("vp", sys.argv[1])
vp = importlib.util.module_from_spec(spec); spec.loader.exec_module(vp)
vp.REBOOT_FILE = Path(tempfile.mkdtemp()) / "reboot"
base = {"model": "a", "model_name": "A", "use_higher_bitrate": False, "use_konik_server": False, "no_logging": False,
        "uploads_disabled": False, "lane_change": 1}
now = types.SimpleNamespace(**base)

Variables.fresh = {**base, "lane_change": 2}                       # ordinary toggle: applies now, no prompt
assert vp.reload_toggles(now).lane_change == 2 and not vp.reboot_needed()

Variables.fresh = {**base, "lane_change": 2, "model": "b", "model_name": "B"}   # different driving model
t = vp.reload_toggles(now)
assert (t.model, t.model_name, t.lane_change) == ("a", "A", 2) and vp.reboot_needed()
assert json.loads(memory["FrogPilotToggles"])["model"] == "a"      # what every other process reads

class P(dict):
  def put(self, k, v): self[k] = v
  def remove(self, k): self.pop(k, None)
root = Path(tempfile.mkdtemp())
vp.switch_vehicle_profile(P(), "2T3RWRFV0PW000001", "TOYOTA_RAV4_TSS2", root=root, settings_keys=set())
assert not vp.reboot_needed()                                      # next start clears the prompt
print("reboot prompt tests passed")
