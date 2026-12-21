"""Runs FrogPilot's real curve learner across a car swap.
Usage: python3 test_curve_reload.py /path/to/FrogPilot"""
import importlib.util, json, sys, types
from pathlib import Path

repo = Path(sys.argv[1]); sys.dont_write_bytecode = True
def module(name, **values):
  m = types.ModuleType(name); m.__dict__.update(values); sys.modules[name] = m
def load(name, path):
  spec = importlib.util.spec_from_file_location(name, repo / path); m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m

class P(dict):
  def put_nonblocking(self, k, v): self[k] = v
  put_float_nonblocking = put_nonblocking
params = P(CurvatureData=json.dumps({"curves": [3.0] * 100}))
for n in ("openpilot", "openpilot.common", "openpilot.selfdrive", "openpilot.selfdrive.controls", "openpilot.selfdrive.controls.lib",
          "openpilot.frogpilot", "openpilot.frogpilot.controls", "openpilot.frogpilot.controls.lib"): module(n)
module("numpy", mean=lambda v: sum(v) / len(v), percentile=lambda v, _: max(v))
module("openpilot.common.realtime", DT_MDL=0.05)
module("openpilot.selfdrive.controls.lib.drive_helpers", MAX_LATERAL_ACCEL_NO_ROLL=3.0)
fv = types.SimpleNamespace(params=params, DEFAULT_LATERAL_ACCELERATION=2.0, CURVE_SPEED_PROFILES={"GENTLE": 0, "STANDARD": 1, "SPORT": 2, "AUTO": 3})
module("openpilot.frogpilot.common", frogpilot_utilities=None, frogpilot_variables=fv)
lib = "openpilot.frogpilot.controls.lib."
load(lib + "curve_speed_profile_learner", "frogpilot/controls/lib/curve_speed_profile_learner.py")
load(lib + "max_lateral_acceleration_learner", "frogpilot/controls/lib/max_lateral_acceleration_learner.py")
csc = load(lib + "curve_speed_controller", "frogpilot/controls/lib/curve_speed_controller.py").CurveSpeedController(types.SimpleNamespace(frogpilot_planner=None))

assert csc.profile_learner.calibrated_lateral_acceleration == 3.0   # starts with the previous car's curves
params["CurvatureData"] = json.dumps({"curves": [1.5] * 100}); csc.reload_profile()
assert csc.profile_learner.calibrated_lateral_acceleration == 1.5 == params["CalibratedLateralAcceleration"]
params.pop("CurvatureData"); csc.reload_profile()                   # a car with nothing learned yet
assert csc.profile_learner.curve_values == [] and csc.profile_learner.calibrated_lateral_acceleration == 2.0
print("curve reload tests passed")
